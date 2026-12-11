import io
import re
import threading
from collections import OrderedDict

import httpx
from PyPDF2 import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.pdfgen import canvas


class TemplateCache:
    """Thread-safe LRU cache for template PDF bytes, keyed by URL."""

    def __init__(self, max_entries: int):
        self._max_entries = max_entries
        self._data: OrderedDict[str, bytes] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            if key not in self._data:
                return None
            self._data.move_to_end(key)  # mark as most recently used
            return self._data[key]

    def set(self, key: str, value: bytes) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self._max_entries:
                self._data.popitem(last=False)  # evict least recently used

    def invalidate(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


TEMPLATE_CACHE = TemplateCache(max_entries=32)


def invalidate_template(template_url: str) -> None:
    """Drop a cached template. Call this whenever a template's file changes."""
    TEMPLATE_CACHE.invalidate(template_url)


def _fetch_template(template_url: str) -> bytes:
    cached = TEMPLATE_CACHE.get(template_url)
    if cached is not None:
        return cached

    response = httpx.get(template_url, timeout=30)
    response.raise_for_status()  # failed downloads are never cached

    TEMPLATE_CACHE.set(template_url, response.content)
    return response.content


def _normalize_hex(value: str) -> str:
    """Expand 3-digit hex (#RGB) to 6-digit (#RRGGBB); ReportLab parses hex as a plain integer."""
    value = value.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", value):
        return "#" + "".join(c * 2 for c in value[1:])
    return value


def _to_pdf_color(value: str | None):
    if not value:
        return colors.white

    try:
        return colors.HexColor(_normalize_hex(value))
    except Exception:
        return colors.white


def generate_certificate_pdf_bytes(
    template_url: str,
    recipient_name: str,
    name_x_pos: float,
    name_y_pos: float,
    font_size: float,
    font_color: str | None,
) -> bytes:
    template_bytes = _fetch_template(template_url)

    reader = PdfReader(io.BytesIO(template_bytes))
    writer = PdfWriter()

    first_page = reader.pages[0]
    page_width = float(first_page.mediabox.width)
    page_height = float(first_page.mediabox.height)

    packet = io.BytesIO()
    canvas_obj = canvas.Canvas(packet, pagesize=(page_width, page_height))
    canvas_obj.setFont("Helvetica", font_size)
    canvas_obj.setFillColor(_to_pdf_color(font_color))
    canvas_obj.drawCentredString(name_x_pos, name_y_pos, recipient_name)
    canvas_obj.save()
    packet.seek(0)

    overlay = PdfReader(packet)
    first_page.merge_page(overlay.pages[0])
    writer.add_page(first_page)

    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()
