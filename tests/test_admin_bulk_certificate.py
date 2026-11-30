from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from main import app
from models.models import BulkAddCertificateRequestModel, BulkRecipientModel
from services.database import add_certificates_bulk
from utils.auth import verify_admin


app.dependency_overrides[verify_admin] = lambda: {"email": "admin@test.com", "roles": ["certify-admin"]}
client = TestClient(app)


SAMPLE_BULK_PAYLOAD = {
    "template_id": 1,
    "recipients": [
        {"recipient_name": "Alice", "recipient_email": "alice@example.com"},
        {"recipient_name": "Bob", "recipient_email": "bob@example.com"},
    ],
    "event_name": "Hackathon 2026",
    "event_date": "2026-10-15",
}


@patch("routers.admin.add_certificates_bulk")
def test_bulk_issuance_success(mock_add_bulk):
    mock_add_bulk.return_value = [
        {
            "id": 1,
            "certificate_id": "CERT00000001",
            "template_id": 1,
            "recipient_name": "Alice",
            "recipient_email": "alice@example.com",
            "event_name": "Hackathon 2026",
            "event_date": "2026-10-15",
        },
        {
            "id": 2,
            "certificate_id": "CERT00000002",
            "template_id": 1,
            "recipient_name": "Bob",
            "recipient_email": "bob@example.com",
            "event_name": "Hackathon 2026",
            "event_date": "2026-10-15",
        },
    ]

    response = client.post("/api/admin/certificates/bulk", json=SAMPLE_BULK_PAYLOAD)

    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["total"] == 2
    assert data["certificate_ids"] == ["CERT00000001", "CERT00000002"]
    assert len(data["certificates"]) == 2
    mock_add_bulk.assert_called_once()


@patch("routers.admin.add_certificates_bulk")
def test_bulk_issuance_template_not_found(mock_add_bulk):
    mock_add_bulk.side_effect = ValueError("Template with id=999 not found")

    payload = dict(SAMPLE_BULK_PAYLOAD, template_id=999)
    response = client.post("/api/admin/certificates/bulk", json=payload)

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_bulk_issuance_empty_recipients_rejected():
    payload = {
        "template_id": 1,
        "recipients": [],
        "event_name": "Hackathon 2026",
    }
    response = client.post("/api/admin/certificates/bulk", json=payload)
    assert response.status_code == 422


def test_bulk_issuance_missing_recipient_fields_rejected():
    payload = {
        "template_id": 1,
        "recipients": [{"recipient_name": "Alice"}],  # missing recipient_email
    }
    response = client.post("/api/admin/certificates/bulk", json=payload)
    assert response.status_code == 422


@patch("services.database.get_supabase_client")
def test_add_certificates_bulk_service_success(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    # 1. Mock template exists check
    mock_client.table("templates").select("id").eq("id", 1).limit(1).execute.return_value = MagicMock(
        data=[{"id": 1}]
    )

    # 2. Mock batch insert
    inserted_records = [
        {"id": 101, "certificate_id": "CERT00000001", "recipient_name": "Alice"},
        {"id": 102, "certificate_id": "CERT00000002", "recipient_name": "Bob"},
    ]
    mock_client.table("certificates").insert.return_value.execute.return_value = MagicMock(
        data=inserted_records
    )

    req = BulkAddCertificateRequestModel(
        template_id=1,
        recipients=[
            BulkRecipientModel(recipient_name="Alice", recipient_email="alice@example.com"),
            BulkRecipientModel(recipient_name="Bob", recipient_email="bob@example.com"),
        ],
        event_name="Hackathon 2026",
        event_date="2026-10-15",
    )

    result = add_certificates_bulk(req)

    assert result == inserted_records
    # Verify batch insert was called with a list of 2 payloads
    call_args = mock_client.table("certificates").insert.call_args[0][0]
    assert isinstance(call_args, list)
    assert len(call_args) == 2
    assert call_args[0]["recipient_name"] == "Alice"
    assert call_args[0]["template_id"] == 1
    assert call_args[0]["event_name"] == "Hackathon 2026"
    assert call_args[1]["recipient_name"] == "Bob"
    # Ensure generated certificate IDs are unique and present
    assert len(call_args[0]["certificate_id"]) > 0
    assert len(call_args[1]["certificate_id"]) > 0
    assert call_args[0]["certificate_id"] != call_args[1]["certificate_id"]


@patch("services.database.get_supabase_client")
def test_add_certificates_bulk_service_template_not_found(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    # Template does not exist
    mock_client.table("templates").select("id").eq("id", 999).limit(1).execute.return_value = MagicMock(
        data=[]
    )

    req = BulkAddCertificateRequestModel(
        template_id=999,
        recipients=[
            BulkRecipientModel(recipient_name="Alice", recipient_email="alice@example.com"),
        ],
    )

    with pytest.raises(ValueError, match="Template with id=999 not found"):
        add_certificates_bulk(req)


@patch("services.database.get_supabase_client")
def test_add_certificates_bulk_service_insert_failure(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    # Template exists
    mock_client.table("templates").select("id").eq("id", 1).limit(1).execute.return_value = MagicMock(
        data=[{"id": 1}]
    )

    # Insert returns empty data
    mock_client.table("certificates").insert.return_value.execute.return_value = MagicMock(
        data=[]
    )

    req = BulkAddCertificateRequestModel(
        template_id=1,
        recipients=[
            BulkRecipientModel(recipient_name="Alice", recipient_email="alice@example.com"),
        ],
    )

    with pytest.raises(ValueError, match="Failed to insert certificate records"):
        add_certificates_bulk(req)
