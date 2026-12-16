from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app import main


client = TestClient(main.app)


def test_health():
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness(monkeypatch):
    mock_engine = MagicMock()

    monkeypatch.setattr(main, "engine", mock_engine)

    response = client.get("/api/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}

    mock_engine.connect.assert_called_once()

    connection = mock_engine.connect.return_value.__enter__.return_value
    connection.execute.assert_called_once()


def test_readiness_database_unavailable(monkeypatch):
    mock_engine = MagicMock()

    mock_engine.connect.side_effect = SQLAlchemyError(
        "Simulated database failure"
    )

    monkeypatch.setattr(main, "engine", mock_engine)

    response = client.get("/api/ready")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Database unavailable"
    }

    assert "Simulated database failure" not in response.text
