import logging

import psycopg
import pytest
from opentelemetry import metrics
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from pay_recon_job import check, main
from pay_recon_job.rules import RULES

E2E_1 = "E1234567820261214153000abcdefghij1"


def violations(recon_url):
    with psycopg.connect(recon_url) as conn:
        return {rule: n for rule, n in check(conn).items() if n}


def test_baseline_breaks_no_rule(admin, recon_url):
    assert violations(recon_url) == {}


@pytest.mark.parametrize("amount_cents", [10, -10])
def test_rule_1_transaction_sums_zero(admin, recon_url, amount_cents):
    admin.execute(
        "INSERT INTO ledger.entry VALUES ('t-bad', 'internal:spi', NULL, %s, now())",
        [amount_cents],
    )
    assert violations(recon_url) == {"1_transacao_soma_zero": 1}


def test_rule_2_available_never_negative(admin, recon_url):
    admin.execute(
        "INSERT INTO ledger.reservation VALUES ('pay-3', 'acc-1', 98451, 'OPEN', now(), NULL)"
    )
    assert violations(recon_url) == {"2_disponivel_nunca_negativo": 1}


def test_rule_2_zero_available_is_fine(admin, recon_url):
    admin.execute(
        "INSERT INTO ledger.reservation VALUES ('pay-3', 'acc-1', 98450, 'OPEN', now(), NULL)"
    )
    assert violations(recon_url) == {}


def test_rule_3_posted_equals_entries(admin, recon_url):
    admin.execute("UPDATE ledger.account SET posted_cents = posted_cents + 1")
    admin.execute(
        "UPDATE query.account SET posted_cents = posted_cents + 1,"
        " available_cents = available_cents + 1"
    )
    assert violations(recon_url) == {"3_lancado_igual_lancamentos": 1}


def test_rule_4_reservation_ends_once(admin, recon_url):
    # Efetivada duas vezes, com saldo e leitura acompanhando: só a regra 4 quebra.
    admin.execute(
        "INSERT INTO ledger.entry VALUES"
        " ('settle-again', 'acc-1', 'pay-1', -1050, now()),"
        " ('settle-again', 'internal:spi', 'pay-1', 1050, now())"
    )
    admin.execute("UPDATE ledger.account SET posted_cents = posted_cents - 1050")
    admin.execute(
        "UPDATE query.account SET posted_cents = posted_cents - 1050,"
        " available_cents = available_cents - 1050"
    )
    assert violations(recon_url) == {"4_reserva_termina_uma_vez": 1}


def test_rule_4_open_reservation_with_debit(admin, recon_url):
    admin.execute(
        "UPDATE ledger.reservation SET state = 'OPEN' WHERE payment_id = 'pay-1'"
    )
    assert violations(recon_url)["4_reserva_termina_uma_vez"] == 1


@pytest.mark.parametrize(
    ("remove", "expected"),
    [
        # Falta no SPI: o lado do comando acusa.
        ("DELETE FROM spi_sim.statement", {"5_liquidado_nos_tres_lados": 1}),
        # Falta no ledger: o comando acusa, e a reserva liberada com débito quebra a regra 4.
        (
            "UPDATE ledger.reservation SET state = 'RELEASED' WHERE payment_id = 'pay-1'",
            {"4_reserva_termina_uma_vez": 1, "5_liquidado_nos_tres_lados": 1},
        ),
        # Falta no comando: o ledger e o SPI acusam, um cada.
        (
            "UPDATE command.payment SET status = 'UNKNOWN' WHERE payment_id = 'pay-1'",
            {"5_liquidado_nos_tres_lados": 2},
        ),
    ],
)
def test_rule_5_settled_on_three_sides(admin, recon_url, remove, expected):
    admin.execute(remove)
    assert violations(recon_url) == expected


def test_rule_6_read_model_equals_ledger(admin, recon_url):
    admin.execute("UPDATE query.account SET available_cents = available_cents - 1")
    assert violations(recon_url) == {"6_leitura_igual_ledger": 1}


def test_rule_6_missing_read_model(admin, recon_url):
    admin.execute("DELETE FROM query.account")
    assert violations(recon_url) == {"6_leitura_igual_ledger": 1}


def test_rules_5_and_6_ignore_records_younger_than_60s(admin, recon_url):
    # Pagamento liquidado agora, ainda sem ledger e SPI; a leitura ainda não viu o saldo novo.
    admin.execute(
        "INSERT INTO command.payment VALUES ('pay-3', 'E3', 'SETTLED', now())"
    )
    # Reserva efetivada há 59 s, sem o comando saber; extrato do SPI sem nenhum dos dois.
    admin.execute(
        "INSERT INTO ledger.reservation VALUES"
        " ('pay-4', 'acc-1', 10, 'SETTLED', now() - interval '2 min', now() - interval '59 s')"
    )
    admin.execute(
        "INSERT INTO ledger.entry VALUES"
        " ('settle-pay-4', 'acc-1', 'pay-4', -10, now() - interval '59 s'),"
        " ('settle-pay-4', 'internal:spi', 'pay-4', 10, now() - interval '59 s')"
    )
    admin.execute("UPDATE ledger.account SET posted_cents = posted_cents - 10")
    admin.execute(
        "INSERT INTO spi_sim.statement VALUES ('E5', 10, now() - interval '59 s')"
    )
    assert violations(recon_url) == {}


def test_recon_role_is_read_only(admin, recon_url):
    with psycopg.connect(recon_url) as conn, pytest.raises(psycopg.errors.Error):
        conn.execute("DELETE FROM ledger.entry")


def test_main_reports_each_rule_and_fails_on_violation(
    admin, recon_url, monkeypatch, caplog
):
    reader = InMemoryMetricReader()
    metrics.set_meter_provider(MeterProvider(metric_readers=[reader]))
    monkeypatch.setenv("DATABASE_URL", recon_url)
    caplog.set_level(logging.INFO)
    assert main() == 0
    admin.execute("DELETE FROM query.account")
    assert main() == 1
    assert "rule=6_leitura_igual_ledger violations=1" in caplog.text
    assert "rule=1_transacao_soma_zero violations=0" in caplog.text
    points = {
        point.attributes["rule"]: point.value
        for metric in reader.get_metrics_data()
        .resource_metrics[0]
        .scope_metrics[0]
        .metrics
        for point in metric.data.data_points
    }
    assert points == {rule: int(rule.startswith("6_")) for rule in RULES}
