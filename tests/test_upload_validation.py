import asyncio
import io
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from main import app
from services.storage import upload_badge, upload_template
from utils.auth import verify_admin

app.dependency_overrides[verify_admin] = lambda: {"email": "admin@test.com"}
client = TestClient(app)

FORM = {"font_size": "24", "font_color": "#000000", "name_x_pos": "100", "name_y_pos": "200"}


def _upload(data: bytes, filename: str, content_type: str) -> UploadFile:
    return UploadFile(
        file=io.BytesIO(data),
        filename=filename,
        headers=Headers({"content-type": content_type}),
    )


def _storage():
    storage = MagicMock()
    storage.get_public_url.return_value = "https://example.com/file"
    supabase = MagicMock()
    supabase.storage.from_.return_value = storage
    return supabase, storage


# --- file signatures ---------------------------------------------------------

@patch("services.storage.get_supabase_client")
def test_template_with_pdf_type_but_png_bytes_is_rejected(mock_client):
    supabase, storage = _storage()
    mock_client.return_value = supabase
    fake = _upload(b"\x89PNG\r\n\x1a\nnot a pdf", "renamed.pdf", "application/pdf")

    with pytest.raises(HTTPException) as exc:
        asyncio.run(upload_template(fake))

    assert exc.value.status_code == 422
    storage.upload.assert_not_called()


@patch("services.storage.get_supabase_client")
def test_real_pdf_template_is_uploaded(mock_client):
    supabase, storage = _storage()
    mock_client.return_value = supabase

    result = asyncio.run(upload_template(_upload(b"%PDF-1.7\n...", "t.pdf", "application/pdf")))

    storage.upload.assert_called_once()
    assert result["public_url"] == "https://example.com/file"


@patch("services.storage.get_supabase_client")
def test_badge_with_image_type_but_other_bytes_is_rejected(mock_client):
    supabase, storage = _storage()
    mock_client.return_value = supabase

    with pytest.raises(HTTPException) as exc:
        asyncio.run(upload_badge(_upload(b"<svg></svg>", "b.png", "image/png")))

    assert exc.value.status_code == 400
    storage.upload.assert_not_called()


@pytest.mark.parametrize(
    "data,content_type",
    [(b"\x89PNG\r\n\x1a\n....", "image/png"), (b"\xff\xd8\xff\xe0....", "image/jpeg")],
)
@patch("services.storage.get_supabase_client")
def test_real_badge_images_are_uploaded(mock_client, data, content_type):
    supabase, storage = _storage()
    mock_client.return_value = supabase

    asyncio.run(upload_badge(_upload(data, "b", content_type)))

    storage.upload.assert_called_once()


# --- font size ---------------------------------------------------------------

@pytest.mark.parametrize("font_size", ["abc", "0", "-5"])
def test_invalid_font_size_is_422_not_500(font_size):
    files = {"template": ("t.pdf", b"%PDF-1.4 fake", "application/pdf")}
    response = client.post("/api/admin/add/template", data={**FORM, "font_size": font_size}, files=files)
    assert response.status_code == 422


# --- cleanup when the DB insert fails ----------------------------------------

@patch("services.supabase_client.get_supabase_client")
@patch("routers.admin.add_template", side_effect=ValueError("insert failed"))
@patch("routers.admin.upload_template")
def test_template_file_removed_when_record_fails(mock_upload, _mock_add, mock_client):
    mock_upload.return_value = {"file_path": "abc.pdf", "public_url": "https://example.com/abc.pdf", "filename": "t.pdf"}
    supabase, storage = _storage()
    mock_client.return_value = supabase

    files = {"template": ("t.pdf", b"%PDF-1.4 fake", "application/pdf")}
    response = client.post("/api/admin/add/template", data=FORM, files=files)

    assert response.status_code == 500
    storage.remove.assert_called_once_with(["abc.pdf"])
