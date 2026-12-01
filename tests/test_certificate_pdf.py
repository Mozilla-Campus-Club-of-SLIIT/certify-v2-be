from unittest.mock import MagicMock, patch

import httpx
import pytest
from reportlab.lib import colors

from services import certificate_pdf
from services.certificate_pdf import TemplateCache, _fetch_template, _to_pdf_color


@pytest.fixture(autouse=True)
def clear_template_cache():
    certificate_pdf.TEMPLATE_CACHE.clear()
    yield
    certificate_pdf.TEMPLATE_CACHE.clear()


def _mock_response(content: bytes = b"%PDF-1.4 template"):
    response = MagicMock()
    response.content = content
    response.raise_for_status.return_value = None
    return response


def test_three_digit_hex_white():
    assert _to_pdf_color("#FFF") == colors.Color(1, 1, 1, 1)


def test_three_digit_hex_red():
    assert _to_pdf_color("#F00") == colors.Color(1, 0, 0, 1)


def test_six_digit_unchanged():
    assert _to_pdf_color("#FF0000") == colors.Color(1, 0, 0, 1)


@patch("services.certificate_pdf.httpx.get")
def test_second_fetch_uses_cache(mock_get):
    mock_get.return_value = _mock_response(b"A")

    assert _fetch_template("https://example.com/a.pdf") == b"A"
    assert _fetch_template("https://example.com/a.pdf") == b"A"
    mock_get.assert_called_once()


@patch("services.certificate_pdf.httpx.get")
def test_different_urls_are_cached_separately(mock_get):
    mock_get.side_effect = [_mock_response(b"A"), _mock_response(b"B")]

    assert _fetch_template("https://example.com/a.pdf") == b"A"
    assert _fetch_template("https://example.com/b.pdf") == b"B"
    assert mock_get.call_count == 2


@patch("services.certificate_pdf.httpx.get")
def test_invalidate_forces_redownload(mock_get):
    mock_get.side_effect = [_mock_response(b"old"), _mock_response(b"new")]

    assert _fetch_template("https://example.com/a.pdf") == b"old"
    certificate_pdf.invalidate_template("https://example.com/a.pdf")
    assert _fetch_template("https://example.com/a.pdf") == b"new"
    assert mock_get.call_count == 2


@patch("services.certificate_pdf.httpx.get")
def test_failed_download_is_not_cached(mock_get):
    failing = _mock_response()
    failing.raise_for_status.side_effect = httpx.HTTPStatusError(
        "boom", request=MagicMock(), response=MagicMock()
    )
    mock_get.side_effect = [failing, _mock_response(b"ok")]

    with pytest.raises(httpx.HTTPStatusError):
        _fetch_template("https://example.com/a.pdf")

    assert _fetch_template("https://example.com/a.pdf") == b"ok"
    assert mock_get.call_count == 2


def test_least_recently_used_entry_is_evicted():
    cache = TemplateCache(max_entries=2)
    cache.set("a", b"1")
    cache.set("b", b"2")
    cache.get("a")  # "a" is now more recent than "b"
    cache.set("c", b"3")  # should evict "b"

    assert cache.get("b") is None
    assert cache.get("a") == b"1"
    assert cache.get("c") == b"3"
