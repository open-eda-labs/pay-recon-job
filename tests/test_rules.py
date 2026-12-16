import logging

import psycopg
import pytest

import pay_recon_job
from pay_recon_job import check, main
from pay_recon_job.rules import RULES

BROKEN = {"0_quebrada": "SELECT count(*) FROM ledger.nao_existe", **RULES}


def violations(url):
    with psycopg.connect(url) as conn:
        return {rule: n for rule, n in check(conn).items() if n != 0}


def test_baseline_breaks_no_rule(admin, recon_url):
    assert violations(recon_url) == {}


@pytest.mark.parametrize("amount_cents", [10, -10])
def test_rule_1_transaction_sums_zero(admin, recon_url, amount_cents):
    admin.execute(
        "INSERT INTO ledger.entry (transaction_id, account_id, payment_id, amount_cents,"
        " booked_at) VALUES ('t-bad', 'internal:spi', NULL, %s, now())",
        [amount_cents],
    )
    assert violations(recon_url) == {"1_transacao_soma_zero": 1}


def test_rule_2_available_never_negative(admin, recon_url):
    admin.execute(
        "INSERT INTO ledger.reservation VALUES ('00000000-0000-0000-0000-000000000003', 'acc-1', 98451, 'OPEN', now(), NULL)"
    )
    assert violations(recon_url) == {"2_disponivel_nunca_negativo": 1}


def test_rule_2_zero_available_is_fine(admin, recon_url):
    admin.execute(
        "INSERT INTO ledger.reservation VALUES ('00000000-0000-0000-0000-000000000003', 'acc-1', 98450, 'OPEN', now(), NULL)"
    )
    assert violations(recon_url) == {}


@pytest.mark.parametrize("delta", [1, -1])
def test_rule_3_posted_equals_entries(admin, recon_url, delta):
    admin.execute("UPDATE ledger.account SET posted_cents = posted_cents + %s", [delta])
    admin.execute(
        "UPDATE query.account SET posted_cents = posted_cents + %s,"
        " available_cents = available_cents + %s",
        [delta, delta],
    )
    assert violations(recon_url) == {"3_lancado_igual_lancamentos": 1}


def test_rule_4_reservation_ends_once(admin, recon_url):
    # Efetivada duas vezes, com saldo e leitura acompanhando: só a regra 4 quebra.
    admin.execute(
        "INSERT INTO ledger.entry"
        " (transaction_id, account_id, payment_id, amount_cents, booked_at) VALUES"
        " ('settle-again', 'acc-1', '00000000-0000-0000-0000-000000000001', -1050, now()),"
        " ('settle-again', 'internal:spi', '00000000-0000-0000-0000-000000000001', 1050, now())"
    )
    admin.execute("UPDATE ledger.account SET posted_cents = posted_cents - 1050")
    admin.execute(
        "UPDATE query.account SET posted_cents = posted_cents - 1050,"
        " available_cents = available_cents - 1050"
    )
    assert violations(recon_url) == {"4_reserva_termina_uma_vez": 1}


def test_rule_4_open_reservation_with_debit(admin, recon_url):
    admin.execute(
        "UPDATE ledger.reservation SET state = 'OPEN' WHERE payment_id = '00000000-0000-0000-0000-000000000001'"
    )
    assert violations(recon_url)["4_reserva_termina_uma_vez"] == 1


def test_rule_4_settled_reservation_without_debit(admin, recon_url):
    # Agora: as regras 5 e 6 ainda não olham esta mudança.
    admin.execute(
        "UPDATE ledger.reservation SET state = 'SETTLED', finished_at = now()"
        " WHERE payment_id = '00000000-0000-0000-0000-000000000002'"
    )
    assert violations(recon_url) == {"4_reserva_termina_uma_vez": 1}


@pytest.mark.parametrize(
    ("remove", "expected"),
    [
        # Falta no SPI: o lado do comando acusa.
        ("DELETE FROM spi_sim.statement", {"5_liquidado_nos_tres_lados": 1}),
        # Falta no ledger: o comando acusa, e a reserva liberada com débito quebra a regra 4.
        (
            "UPDATE ledger.reservation SET state = 'RELEASED' WHERE payment_id = '00000000-0000-0000-0000-000000000001'",
            {"4_reserva_termina_uma_vez": 1, "5_liquidado_nos_tres_lados": 1},
        ),
        # Falta no comando: o ledger e o SPI acusam, um cada.
        (
            "UPDATE command.payments SET status = 'UNKNOWN' WHERE id = '00000000-0000-0000-0000-000000000001'",
            {"5_liquidado_nos_tres_lados": 2},
        ),
    ],
)
def test_rule_5_settled_on_three_sides(admin, recon_url, remove, expected):
    admin.execute(remove)
    assert violations(recon_url) == expected


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE query.account SET available_cents = available_cents - 1",
        "UPDATE query.account SET posted_cents = posted_cents - 1",
        "DELETE FROM query.account",
    ],
)
def test_rule_6_read_model_equals_ledger(admin, recon_url, change):
    admin.execute(change)
    assert violations(recon_url) == {"6_leitura_igual_ledger": 1}


def test_rule_6_account_without_activity(admin, recon_url):
    # Sem lançamento nem reserva, a conta não tem idade: conta como antiga.
    admin.execute("INSERT INTO ledger.account (id, version) VALUES ('acc-2', 1)")
    assert violations(recon_url) == {"6_leitura_igual_ledger": 1}


def test_rules_5_and_6_ignore_records_younger_than_60s(admin, recon_url):
    # Pagamento liquidado agora, ainda sem ledger e SPI; a leitura ainda não viu o saldo novo.
    admin.execute(
        "INSERT INTO command.payments VALUES"
        " ('00000000-0000-0000-0000-000000000003', 'E3', 'SETTLED', 'done', now())"
    )
    # Reserva efetivada há 50 s, sem o comando saber; extrato do SPI sem nenhum dos dois.
    admin.execute(
        "INSERT INTO ledger.reservation VALUES"
        " ('00000000-0000-0000-0000-000000000004', 'acc-1', 10, 'SETTLED', now() - interval '2 min', now() - interval '50 s')"
    )
    admin.execute(
        "INSERT INTO ledger.entry"
        " (transaction_id, account_id, payment_id, amount_cents, booked_at) VALUES"
        " ('settle-pay-4', 'acc-1', '00000000-0000-0000-0000-000000000004', -10, now() - interval '50 s'),"
        " ('settle-pay-4', 'internal:spi', '00000000-0000-0000-0000-000000000004', 10, now() - interval '50 s')"
    )
    admin.execute("UPDATE ledger.account SET posted_cents = posted_cents - 10")
    admin.execute(
        "INSERT INTO spi_sim.statement VALUES ('E5', '12345678', 10, now() - interval '50 s')"
    )
    assert violations(recon_url) == {}


def test_recon_role_is_read_only(admin, recon_url):
    with psycopg.connect(recon_url) as conn, pytest.raises(psycopg.errors.Error):
        conn.execute("DELETE FROM ledger.entry")


def test_check_is_read_only_even_for_a_writer(admin, admin_url, monkeypatch):
    rules = {
        "escrita": "WITH d AS (DELETE FROM ledger.entry RETURNING 1) SELECT count(*) FROM d"
    }
    monkeypatch.setattr(pay_recon_job, "RULES", rules)
    assert violations(admin_url) == {"escrita": None}
    assert admin.execute("SELECT count(*) FROM ledger.entry").fetchone() == (4,)


def test_broken_rule_does_not_hide_the_others(admin, recon_url, monkeypatch, caplog):
    monkeypatch.setattr(pay_recon_job, "RULES", BROKEN)
    admin.execute("DELETE FROM query.account")
    assert violations(recon_url) == {"0_quebrada": None, "6_leitura_igual_ledger": 1}
    assert "rule=0_quebrada error=UndefinedTable" in caplog.text


def gauges(reader):
    data = reader.get_metrics_data().resource_metrics[0].scope_metrics[0].metrics
    return {
        (metric.name, point.attributes["rule"]): point.value
        for metric in data
        for point in metric.data.data_points
    }


def test_main_reports_each_rule_and_fails_on_violation(
    admin, recon_url, monkeypatch, caplog, metric_reader
):
    monkeypatch.setenv("DATABASE_URL", recon_url)
    caplog.set_level(logging.INFO)
    assert main() == 0
    admin.execute("DELETE FROM query.account")
    assert main() == 1
    assert "rule=6_leitura_igual_ledger violations=1" in caplog.text
    assert "rule=1_transacao_soma_zero violations=0" in caplog.text
    points = gauges(metric_reader)
    for rule in RULES:
        assert points["recon.violations", rule] == int(rule.startswith("6_"))
        assert points["recon.errors", rule] == 0


def test_main_fails_on_broken_rule(admin, recon_url, monkeypatch, metric_reader):
    monkeypatch.setenv("DATABASE_URL", recon_url)
    monkeypatch.setattr(pay_recon_job, "RULES", BROKEN)
    assert main() == 1
    points = gauges(metric_reader)
    assert points["recon.errors", "0_quebrada"] == 1
    assert points["recon.violations", "1_transacao_soma_zero"] == 0
