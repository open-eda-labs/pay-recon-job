import os
import re
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from opentelemetry import metrics
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from psycopg import sql

HERE = Path(__file__).parent


def as_role(url, role):
    parts = urlsplit(url)
    return parts._replace(netloc=f"{role}@{parts.hostname}:{parts.port}").geturl()


def roles_statements():
    """db/roles.sql em comandos soltos: papéis valem no servidor todo e podem já existir."""
    text = (HERE.parent / "contract/db/roles.sql").read_text()
    text = "\n".join(line.split("--")[0] for line in text.splitlines())
    return [statement.strip() for statement in text.split(";") if statement.strip()]


@pytest.fixture(scope="session")
def server_url():
    if url := os.environ.get("DATABASE_URL"):
        yield url
        return
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:18.7", driver=None).with_env(
        "POSTGRES_HOST_AUTH_METHOD",
        "trust",  # papéis do roles.sql não têm senha
    ) as pg:
        yield pg.get_connection_url()


@pytest.fixture(scope="session")
def admin_url(server_url):
    """Banco descartável por sessão: nada de tabela falsa nos esquemas reais do DATABASE_URL."""
    name = f"recon_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = urlsplit(server_url)._replace(path=f"/{name}").geturl()
    with psycopg.connect(url, autocommit=True) as conn:
        roles = {row[0] for row in conn.execute("SELECT rolname FROM pg_roles")}
        for statement in roles_statements():
            created = re.match(r"CREATE ROLE (\w+)", statement)
            if not (created and created[1] in roles):
                conn.execute(statement)
        conn.execute((HERE / "schema.sql").read_text())
    yield url
    with psycopg.connect(server_url, autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
        )


@pytest.fixture
def admin(admin_url):
    """Conexão de superusuário com o estado correto gravado; o teste grava a quebra nela."""
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute((HERE / "baseline.sql").read_text())
        yield conn


@pytest.fixture
def recon_url(admin_url):
    return as_role(admin_url, "pay_recon")


@pytest.fixture(scope="session")
def metric_reader():
    reader = InMemoryMetricReader()
    metrics.set_meter_provider(MeterProvider(metric_readers=[reader]))
    return reader
