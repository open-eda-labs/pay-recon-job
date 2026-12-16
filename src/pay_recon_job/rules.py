"""As seis regras que o sistema confere sozinho (pagamentos.md). Cada consulta conta as quebras.

Os nomes de tabela e coluna seguem as migrações reais dos serviços (tests/schema.sql). A regra 5
depende de command.payments.updated_at (migração 00003 do pay-command-ms). As regras 5 e
6 ignoram registros com menos de 60 s.
"""

# Disponível do ledger: lançado menos reservas abertas. Fonte única para as regras 2 e 6.
OPEN_RESERVATIONS = """(
    SELECT coalesce(sum(r.amount_cents), 0) FROM ledger.reservation r
    WHERE r.account_id = a.id AND r.state = 'OPEN'
)"""

RULES = {
    "1_transacao_soma_zero": """
SELECT count(*) FROM (
    SELECT transaction_id FROM ledger.entry
    GROUP BY transaction_id HAVING sum(amount_cents) <> 0
) t
""",
    "2_disponivel_nunca_negativo": f"""
SELECT count(*) FROM ledger.account a
WHERE a.posted_cents - {OPEN_RESERVATIONS} < 0
""",
    "3_lancado_igual_lancamentos": """
SELECT count(*) FROM ledger.account a
WHERE a.posted_cents <> (
    SELECT coalesce(sum(e.amount_cents), 0) FROM ledger.entry e WHERE e.account_id = a.id
)
""",
    # Efetivada tem um débito só; aberta ou liberada, nenhum.
    "4_reserva_termina_uma_vez": """
SELECT count(*) FROM ledger.reservation r
WHERE (r.state = 'SETTLED')::int <> (
    SELECT count(DISTINCT e.transaction_id) FROM ledger.entry e
    WHERE e.payment_id = r.payment_id AND e.account_id = r.account_id AND e.amount_cents < 0
)
""",
    # Cada lado, com mais de 60 s, precisa existir nos outros dois. O id do comando é uuid; o
    # ledger guarda o mesmo id como texto.
    "5_liquidado_nos_tres_lados": """
SELECT
    (SELECT count(*) FROM command.payments p
     WHERE p.status = 'SETTLED' AND p.updated_at < now() - interval '60 s'
       AND (NOT EXISTS (SELECT FROM ledger.reservation r
                        WHERE r.payment_id = p.id::text AND r.state = 'SETTLED')
            OR NOT EXISTS (SELECT FROM spi_sim.statement s
                           WHERE s.end_to_end_id = p.end_to_end_id)))
  + (SELECT count(*) FROM ledger.reservation r
     WHERE r.state = 'SETTLED' AND r.finished_at < now() - interval '60 s'
       AND NOT EXISTS (SELECT FROM command.payments p
                       WHERE p.id::text = r.payment_id AND p.status = 'SETTLED'))
  + (SELECT count(*) FROM spi_sim.statement s
     WHERE s.settled_at < now() - interval '60 s'
       AND NOT EXISTS (SELECT FROM command.payments p
                       WHERE p.end_to_end_id = s.end_to_end_id AND p.status = 'SETTLED'))
""",
    # A última mudança da conta é o lançamento ou a reserva mais recente; sem nenhum dos
    # dois, a conta conta como antiga.
    "6_leitura_igual_ledger": f"""
SELECT count(*) FROM ledger.account a
LEFT JOIN query.account q ON q.account_id = a.id
WHERE (q.posted_cents, q.available_cents)
      IS DISTINCT FROM (a.posted_cents, a.posted_cents - {OPEN_RESERVATIONS})
  AND coalesce(greatest(
      (SELECT max(e.booked_at) FROM ledger.entry e WHERE e.account_id = a.id),
      (SELECT max(greatest(r.created_at, r.finished_at)) FROM ledger.reservation r
       WHERE r.account_id = a.id)
  ), '-infinity') < now() - interval '60 s'
""",
}
