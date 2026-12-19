import logging

import psycopg
from opentelemetry import metrics
from pydantic_settings import BaseSettings

from pay_recon_job.rules import RULES

log = logging.getLogger(__name__)
meter = metrics.get_meter(__name__)
violations = meter.create_gauge(
    "recon.violations",
    description="Quebras de cada regra do sistema na última conferência",
)
errors = meter.create_gauge(
    "recon.errors",
    description="1 quando a consulta da regra falhou na última conferência",
)


class Settings(BaseSettings):
    database_url: str


def check(conn):
    """Quebras por regra; None quando a consulta da regra falhou."""
    # Uma foto só do banco: as regras cruzam esquemas e precisam ver o mesmo instante.
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    # Só leitura também do lado do job, qualquer que seja o papel da conexão.
    conn.read_only = True
    counts = {}
    with conn.transaction():
        for rule, sql in RULES.items():
            try:
                # SAVEPOINT: uma consulta quebrada não esconde as outras regras.
                with conn.transaction():
                    counts[rule] = conn.execute(sql).fetchone()[0]
            except psycopg.Error as error:
                log.error("rule=%s error=%s", rule, type(error).__name__)
                counts[rule] = None
    return counts


def main():
    logging.basicConfig(level=logging.INFO)
    # Prazos explícitos: sem eles, o libpq espera para sempre e o job nunca termina.
    with psycopg.connect(
        Settings().database_url,
        connect_timeout=10,
        options="-c statement_timeout=60s",
    ) as conn:
        counts = check(conn)
    for rule, count in counts.items():
        errors.set(int(count is None), {"rule": rule})
        if count is not None:
            violations.set(count, {"rule": rule})
            level = logging.ERROR if count else logging.INFO
            log.log(level, "rule=%s violations=%d", rule, count)
    # Código de saída 1 marca o job como falho no Kubernetes, além da métrica. None != 0:
    # regra que não rodou também falha o job.
    return int(any(count != 0 for count in counts.values()))
