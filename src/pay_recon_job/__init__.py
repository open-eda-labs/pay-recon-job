import logging

import psycopg
from opentelemetry import metrics
from pydantic_settings import BaseSettings

from pay_recon_job.rules import RULES

log = logging.getLogger(__name__)
violations = metrics.get_meter(__name__).create_gauge(
    "recon.violations",
    description="Quebras de cada regra do sistema na última conferência",
)


class Settings(BaseSettings):
    database_url: str


def check(conn):
    # Uma foto só do banco: as regras cruzam esquemas e precisam ver o mesmo instante.
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    with conn.transaction():
        return {rule: conn.execute(sql).fetchone()[0] for rule, sql in RULES.items()}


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
        violations.set(count, {"rule": rule})
        log.log(
            logging.ERROR if count else logging.INFO,
            "rule=%s violations=%d",
            rule,
            count,
        )
    # Código de saída 1 marca o job como falho no Kubernetes, além da métrica.
    return int(any(counts.values()))
