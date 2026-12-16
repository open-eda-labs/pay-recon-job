-- Um estado correto, com tudo gravado há 2 minutos: nenhuma regra quebra.
-- Pagamentos: ...01 liquidado, ...02 enviado com reserva aberta.
TRUNCATE command.payments, ledger.account, ledger.reservation, ledger.entry, query.account,
    spi_sim.statement;
INSERT INTO ledger.account (id, posted_cents, reserved_cents, version)
VALUES ('acc-1', 98950, 500, 3);
INSERT INTO ledger.entry (transaction_id, account_id, payment_id, amount_cents, booked_at) VALUES
    ('fund-1', 'acc-1', NULL, 100000, now() - interval '2 min'),
    ('fund-1', 'internal:funding', NULL, -100000, now() - interval '2 min'),
    ('settle-1', 'acc-1', '00000000-0000-0000-0000-000000000001', -1050, now() - interval '2 min'),
    ('settle-1', 'internal:spi', '00000000-0000-0000-0000-000000000001', 1050, now() - interval '2 min');
INSERT INTO ledger.reservation VALUES
    ('00000000-0000-0000-0000-000000000001', 'acc-1', 1050, 'SETTLED',
     now() - interval '2 min', now() - interval '2 min'),
    ('00000000-0000-0000-0000-000000000002', 'acc-1', 500, 'OPEN', now() - interval '2 min', NULL);
INSERT INTO command.payments VALUES
    ('00000000-0000-0000-0000-000000000001', 'E1234567820261214153000abcdefghij1', 'SETTLED',
     'done', now() - interval '2 min'),
    ('00000000-0000-0000-0000-000000000002', 'E1234567820261214153000abcdefghij2', 'SENT',
     'await', now() - interval '2 min');
INSERT INTO spi_sim.statement VALUES
    ('E1234567820261214153000abcdefghij1', '12345678', 1050, now() - interval '2 min');
INSERT INTO query.account VALUES ('acc-1', 3, 98950, 98450);
