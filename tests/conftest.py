import os
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest

HERE = Path(__file__).parent


def as_role(url, role):
    parts = urlsplit(url)
    return parts._replace(netloc=f"{role}@{parts.hostname}:{parts.port}").geturl()


@pytest.fixture(scope="session")
def admin_url():
    if url := os.environ.get("DATABASE_URL"):
        yield url  # compose já aplicou db/roles.sql
        return
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:18.7", driver=None).with_env(
        "POSTGRES_HOST_AUTH_METHOD",
        "trust",  # papéis do roles.sql não têm senha
    ) as pg:
        url = pg.get_connection_url()
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute((HERE.parent / "contract/db/roles.sql").read_text())
        yield url


@pytest.fixture(scope="session")
def schema(admin_url):
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute((HERE / "schema.sql").read_text())


@pytest.fixture
def admin(admin_url, schema):
    """Conexão de superusuário com o estado correto gravado; o teste grava a quebra nela."""
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute((HERE / "baseline.sql").read_text())
        yield conn


@pytest.fixture
def recon_url(admin_url):
    return as_role(admin_url, "pay_recon")
