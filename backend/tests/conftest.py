import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


@pytest.fixture(scope="session")
def postgres_test_engine():
    raw_url = os.getenv("TEST_DATABASE_URL")

    if not raw_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    url = make_url(raw_url)

    if (
        url.drivername != "postgresql+psycopg"
        or url.database != "workspaceagent_test"
        or url.host not in {"127.0.0.1", "localhost"}
        or url.query
    ):
        pytest.fail(
            "A dedicated local workspaceagent_test database is required"
        )

    engine = create_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 3,
            "options": "-c statement_timeout=5000 -c lock_timeout=5000",
        },
    )

    try:
        with engine.connect() as connection:
            assert connection.scalar(
                text("SELECT current_database()")
            ) == "workspaceagent_test"

        yield engine

    finally:
        engine.dispose()


@pytest.fixture
def postgres_sessions(postgres_test_engine):
    def reset():
        with postgres_test_engine.begin() as connection:
            connection.execute(text(
                "TRUNCATE TABLE audit_events, approvals, actions, "
                "workflows, sessions, integrations, oauth_states, users"
            ))

    reset()

    try:
        yield sessionmaker(
            bind=postgres_test_engine,
            autoflush=False,
            expire_on_commit=False,
        )

    finally:
        reset()