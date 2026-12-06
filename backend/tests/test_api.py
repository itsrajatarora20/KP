import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.append(str(Path(__file__).resolve().parents[1]))
import app as app_module
from app import app


def test_get_proposal_contains_romantic_and_sorry_lines() -> None:
    client = TestClient(app)

    response = client.get("/api/proposal")
    assert response.status_code == 200

    data = response.json()
    assert data["title"]
    assert data["proposalLine"]
    sorry_value = data["sorryLine"]
    if isinstance(sorry_value, list):
        assert sorry_value
        assert any("sorry" in line.lower() for line in sorry_value)
    else:
        assert "sorry" in sorry_value.lower()


def test_save_response(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("RESPONSE_DB", str(tmp_path / "responses.db"))
    monkeypatch.setenv("RESPONSE_LOG", str(tmp_path / "responses.txt"))
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASS", raising=False)
    client = TestClient(app)

    response = client.post(
        "/api/response",
        json={
            "answer": "yes",
            "note": "Always",
            "proposalId": "proposal-test-1",
            "responderEmail": "parvee@example.com",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "saved"
    assert payload["emailStatus"] == "not_configured"
    assert "saved" in payload["message"].lower()


def test_response_status_and_yes_lock(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("RESPONSE_DB", str(tmp_path / "responses.db"))
    monkeypatch.setenv("RESPONSE_LOG", str(tmp_path / "responses.txt"))
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASS", raising=False)
    client = TestClient(app)

    status_before = client.get(
        "/api/response-status",
        params={"proposalId": "proposal-test-2", "responderEmail": "parvee@example.com"},
    )
    assert status_before.status_code == 200
    assert status_before.json()["yesLocked"] is False

    first_yes = client.post(
        "/api/response",
        json={
            "answer": "yes",
            "note": "First yes",
            "proposalId": "proposal-test-2",
            "responderEmail": "parvee@example.com",
        },
    )
    assert first_yes.status_code == 200

    status_after = client.get(
        "/api/response-status",
        params={"proposalId": "proposal-test-2", "responderEmail": "parvee@example.com"},
    )
    assert status_after.status_code == 200
    assert status_after.json()["yesLocked"] is True

    second_yes = client.post(
        "/api/response",
        json={
            "answer": "yes",
            "note": "Second yes",
            "proposalId": "proposal-test-2",
            "responderEmail": "parvee@example.com",
        },
    )
    assert second_yes.status_code == 409


def test_response_status_falls_back_when_lookup_fails(monkeypatch) -> None:
    def broken_lookup(_proposal_id: str, _responder_email: str) -> bool:
        raise RuntimeError("db unavailable")

    monkeypatch.setattr(app_module, "_has_yes_response", broken_lookup)
    client = TestClient(app)

    response = client.get(
        "/api/response-status",
        params={"proposalId": "proposal-test-3", "responderEmail": "parvee@example.com"},
    )
    assert response.status_code == 200
    assert response.json()["yesLocked"] is False


def test_send_response_email_falls_back_to_smtp(monkeypatch) -> None:
    monkeypatch.setenv("EMAIL_PROVIDER", "auto")
    monkeypatch.setenv("RESEND_API_KEY", "test-resend-key")
    monkeypatch.setenv("SMTP_USER", "smtp-user")
    monkeypatch.setenv("SMTP_PASS", "smtp-pass")

    calls = {"resend": 0, "smtp": 0}

    def fake_resend(_record):
        calls["resend"] += 1
        return False

    def fake_smtp(_record):
        calls["smtp"] += 1
        return True

    monkeypatch.setattr(app_module, "_send_response_email_via_resend", fake_resend)
    monkeypatch.setattr(app_module, "_send_response_email_via_smtp", fake_smtp)

    sent = app_module._send_response_email(
        {
            "answer": "yes",
            "note": "Always",
            "proposalId": "proposal-test-4",
            "responderEmail": "parvee@example.com",
            "timestamp": "2026-01-01T00:00:00+00:00",
        }
    )

    assert sent is True
    assert calls["resend"] == 1
    assert calls["smtp"] == 1


