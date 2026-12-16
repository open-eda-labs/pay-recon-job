# pay-recon-job

Job agendado do workload de pagamentos do open-eda-labs. Confere por SQL as seis "regras que o sistema confere sozinho" nos esquemas dos outros serviços, só leitura, com o papel `pay_recon` (lê todos os esquemas, não escreve; `contract/db/roles.sql`).

Especificação: [pagamentos.md](https://github.com/open-eda-labs/pay-platform/blob/main/docs/pagamentos.md). Plano: [plano-nuvem.md](https://github.com/open-eda-labs/pay-platform/blob/main/docs/plano-nuvem.md), tarefa 4.

## O que sai

Todas as consultas rodam numa transação `REPEATABLE READ` e `READ ONLY`: uma foto só do banco. Cada regra roda num `SAVEPOINT`; uma consulta quebrada vira erro só daquela regra. Para cada regra:

- uma linha de log, `rule=<regra> violations=<n>` (`ERROR` quando n > 0);
- a métrica `recon.violations{rule="<regra>"}`, exportada por OTLP, e `recon.errors{rule="<regra>"}` (1 se a consulta falhou, com a linha `rule=<regra> error=<tipo>`);
- código de saída 1 se alguma regra quebrou ou não rodou, para o Kubernetes marcar o job como falho.

| Regra | Nome | Quebra contada |
|---|---|---|
| 1 | `1_transacao_soma_zero` | transação do ledger cujos lançamentos não somam zero |
| 2 | `2_disponivel_nunca_negativo` | conta com lançado menos reservas abertas abaixo de zero |
| 3 | `3_lancado_igual_lancamentos` | conta com saldo lançado diferente da soma dos lançamentos |
| 4 | `4_reserva_termina_uma_vez` | reserva efetivada sem exatamente um débito, ou aberta/liberada com débito |
| 5 | `5_liquidado_nos_tres_lados` | liquidado há mais de 60 s num lado e ausente em outro (comando, ledger, extrato do SPI) |
| 6 | `6_leitura_igual_ledger` | conta sem mudança há mais de 60 s (ou sem movimento algum) cuja leitura difere do ledger |

As consultas ficam todas em `src/pay_recon_job/rules.py`. As tabelas dos outros serviços nos testes (`tests/schema.sql`) seguem as migrações reais (ledger ce6b8b3; `command.payments`, com `updated_at` da migração 00003, de que a regra 5 depende; `spi_sim.statement`; `query.account`). Os testes criam um banco descartável por sessão, mesmo com `DATABASE_URL`, e o apagam no fim.

## Comandos

```bash
uv sync --locked
uvx ruff@0.17.7 check && uvx ruff@0.17.7 format --check
uv run --frozen pytest   # usa DATABASE_URL; sem ela, sobe postgres:18.7 pelo Testcontainers
DATABASE_URL=postgres://pay_recon@127.0.0.1:5432/postgres uv run pay-recon-job
docker build -t pay-recon-job .
```
