from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from main import app
from models.models import MAX_BULK_RECIPIENTS
from utils.auth import verify_admin

app.dependency_overrides[verify_admin] = lambda: {"email": "admin@test.com"}
client = TestClient(app)


def _payload(recipients):
    return {"template_id": 1, "recipients": recipients}


@pytest.mark.parametrize(
    "recipient",
    [
        {"recipient_name": "", "recipient_email": "a@example.com"},
        {"recipient_name": "   ", "recipient_email": "a@example.com"},
        {"recipient_name": "Alice", "recipient_email": ""},
        {"recipient_name": "Alice", "recipient_email": "not-an-email"},
        {"recipient_name": "Alice", "recipient_email": "a@b"},
    ],
)
@patch("routers.admin.add_certificates_bulk")
def test_invalid_recipient_rejected_before_insert(mock_add, recipient):
    response = client.post("/api/admin/certificates/bulk", json=_payload([recipient]))
    assert response.status_code == 422
    mock_add.assert_not_called()


@patch("routers.admin.add_certificates_bulk")
def test_too_many_recipients_rejected(mock_add):
    recipients = [
        {"recipient_name": f"P{i}", "recipient_email": f"p{i}@example.com"}
        for i in range(MAX_BULK_RECIPIENTS + 1)
    ]
    response = client.post("/api/admin/certificates/bulk", json=_payload(recipients))
    assert response.status_code == 422
    mock_add.assert_not_called()


@patch("routers.admin.add_certificates_bulk")
def test_whitespace_is_trimmed(mock_add):
    mock_add.return_value = [{"certificate_id": "X1"}]
    response = client.post(
        "/api/admin/certificates/bulk",
        json=_payload([{"recipient_name": "  Alice  ", "recipient_email": " alice@example.com "}]),
    )
    assert response.status_code == 200
    sent = mock_add.call_args.args[0].recipients[0]
    assert sent.recipient_name == "Alice"
    assert sent.recipient_email == "alice@example.com"
