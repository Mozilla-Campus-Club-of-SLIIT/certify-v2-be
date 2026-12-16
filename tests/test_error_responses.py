from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from utils.auth import verify_admin

app.dependency_overrides[verify_admin] = lambda: {"email": "admin@test.com"}
client = TestClient(app)


# --- certificate preview -----------------------------------------------------

@patch("routers.certificate.generate_certificate_pdf_bytes")
@patch("routers.certificate.get_template_by_id")
@patch("routers.certificate.get_certificate_by_certificate_id")
def test_preview_failure_does_not_leak_internal_error(mock_cert, mock_template, mock_pdf):
    mock_cert.return_value = {"certificate_id": "C1", "template_id": 1, "recipient_name": "A", "revoked": False}
    mock_template.return_value = {"url": "https://internal.example/secret-bucket/t.pdf"}
    mock_pdf.side_effect = RuntimeError("connect failed: https://internal.example/secret-bucket/t.pdf")

    response = client.get("/api/certificate/C1/preview")

    assert response.status_code == 400
    assert response.json() == {"detail": "Certificate preview could not be generated"}
    assert "secret-bucket" not in response.text


# --- revoke ------------------------------------------------------------------

@patch("routers.admin.revoke_certificate")
def test_revoke_uses_admin_from_token(mock_revoke):
    mock_revoke.return_value = {"certificate_id": "C1", "revoked": True}

    response = client.post(
        "/api/admin/certificates/C1/revoke",
        json={"revoked": True, "reason": "typo", "revoked_by": "someone-else"},
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Certificate revoked successfully"
    certificate_id, request, revoked_by = mock_revoke.call_args.args
    assert certificate_id == "C1"
    assert request.reason == "typo"
    assert revoked_by == "admin@test.com"


@patch("routers.admin.revoke_certificate", side_effect=ValueError("Certificate not found"))
def test_revoke_unknown_certificate_is_404(_mock):
    response = client.post("/api/admin/certificates/NOPE/revoke", json={"revoked": True})
    assert response.status_code == 404


@patch("routers.admin.revoke_certificate", side_effect=RuntimeError("Failed to update certificate record"))
def test_revoke_update_failure_is_500_not_404(_mock):
    response = client.post("/api/admin/certificates/C1/revoke", json={"revoked": False})
    assert response.status_code == 500
