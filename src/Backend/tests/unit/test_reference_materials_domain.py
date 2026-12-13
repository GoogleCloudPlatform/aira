"""Unit tests for Reference Materials domain parsing, security, and grounding."""

from __future__ import annotations

import io
import zipfile

import pypdf
import pytest
from api import errors
from api.domain import reference_materials as rm_domain


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _make_blank_pdf_bytes(num_pages: int = 1) -> bytes:
    writer = pypdf.PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_normalize_mime_handles_browser_aliases_and_empty_type() -> None:
    assert rm_domain.normalize_upload_mime("notes.md", "") == ("md", "text/markdown")
    assert rm_domain.normalize_upload_mime("notes.md", "text/x-markdown") == (
        "md",
        "text/markdown",
    )
    assert rm_domain.normalize_upload_mime("clip.mp3", "audio/mp3") == (
        "mp3",
        "audio/mpeg",
    )
    assert rm_domain.normalize_upload_mime("clip.wav", "audio/x-wav") == (
        "wav",
        "audio/wav",
    )
    assert rm_domain.normalize_upload_mime("clip.m4a", "audio/x-m4a") == (
        "m4a",
        "audio/mp4",
    )
    assert rm_domain.normalize_upload_mime(
        "slides.pptx", "application/octet-stream"
    ) == (
        "pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    with pytest.raises(errors.UnsupportedReferenceMaterialFormat):
        rm_domain.normalize_upload_mime("evil.exe", "application/x-msdownload")


def test_validate_upload_size_enforces_per_format_caps() -> None:
    rm_domain.validate_upload_size("image/png", 14 * 1024 * 1024)
    with pytest.raises(errors.ReferenceMaterialTooLarge):
        rm_domain.validate_upload_size("image/png", 14 * 1024 * 1024 + 1)

    rm_domain.validate_upload_size("audio/mpeg", 50 * 1024 * 1024)
    with pytest.raises(errors.ReferenceMaterialTooLarge):
        rm_domain.validate_upload_size("audio/mpeg", 50 * 1024 * 1024 + 1)

    rm_domain.validate_upload_size("video/mp4", 250 * 1024 * 1024)
    with pytest.raises(errors.ReferenceMaterialTooLarge):
        rm_domain.validate_upload_size("video/mp4", 250 * 1024 * 1024 + 1)


def test_sanitize_disposition_filename_strips_quotes_and_traversal() -> None:
    sanitized = rm_domain.sanitize_disposition_filename('../../bad "quote"\r\n.html')
    assert '"' not in sanitized
    assert "/" not in sanitized
    assert "\\" not in sanitized
    assert "\r" not in sanitized
    assert "\n" not in sanitized
    assert sanitized.endswith(".html")


def test_validate_magic_bytes_rejects_spoofed_headers() -> None:
    rm_domain.validate_magic_bytes("application/pdf", b"%PDF-1.7\n...")
    rm_domain.validate_magic_bytes("image/png", b"\x89PNG\r\n\x1a\n1234")
    rm_domain.validate_magic_bytes("image/jpeg", b"\xff\xd8\xff\xe01234")
    rm_domain.validate_magic_bytes("image/webp", b"RIFF1234WEBPdata")
    with pytest.raises(errors.ReferenceMaterialExtractionError):
        rm_domain.validate_magic_bytes("application/pdf", b"MZ\x90\x00notapdf")
    with pytest.raises(errors.ReferenceMaterialExtractionError):
        rm_domain.validate_magic_bytes("image/png", b"<html><script>alert(1)</script>")


def test_extract_html_strips_scripts_and_styles() -> None:
    raw = (
        b"<html><head><style>body{color:red}</style>"
        b"<script>alert('xss')</script></head>"
        b"<body><h1>Water Cycle</h1>"
        b"<p>Evaporation and condensation.\x00</p></body></html>"
    )
    text = rm_domain.extract_html_text(raw)
    assert "Water Cycle" in text
    assert "Evaporation and condensation." in text
    assert "alert" not in text
    assert "color:red" not in text
    assert "\x00" not in text


def test_extract_docx_and_pptx_happy_path_and_xxe_zip_bomb_guards() -> None:
    docx_bytes = _make_zip_bytes(
        {
            "word/document.xml": (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<w:document xmlns:w='
                b'"http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                b"<w:body><w:p><w:r><w:t>"
                b"Photosynthesis turns light into energy."
                b"</w:t></w:r></w:p></w:body></w:document>"
            )
        }
    )
    assert "Photosynthesis turns light into energy." in rm_domain.extract_docx_text(
        docx_bytes
    )

    pptx_bytes = _make_zip_bytes(
        {
            "ppt/slides/slide1.xml": (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<p:sld xmlns:p='
                b'"http://schemas.openxmlformats.org/presentationml/2006/main" '
                b'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                b"<p:cSld><p:spTree><p:sp><p:txBody>"
                b"<a:p><a:r><a:t>Solar System Planets</a:t></a:r></a:p>"
                b"</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
            )
        }
    )
    assert "Solar System Planets" in rm_domain.extract_pptx_text(pptx_bytes)

    xxe_docx = _make_zip_bytes(
        {
            "word/document.xml": (
                b'<?xml version="1.0"?>'
                b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
                b"<doc>&xxe;</doc>"
            )
        }
    )
    with pytest.raises(errors.ReferenceMaterialExtractionError):
        rm_domain.extract_docx_text(xxe_docx)

    many_entries = _make_zip_bytes({f"e{i}.xml": b"<a/>" for i in range(505)})
    with pytest.raises(errors.ReferenceMaterialExtractionError):
        rm_domain.extract_docx_text(many_entries)


def test_pdf_encryption_detection_and_scanned_page_batching() -> None:
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secret-pass")
    enc_buf = io.BytesIO()
    writer.write(enc_buf)
    with pytest.raises(errors.ReferenceMaterialExtractionError):
        rm_domain.inspect_and_extract_pdf_text(enc_buf.getvalue())

    blank_pdf = _make_blank_pdf_bytes(num_pages=18)
    text, page_count = rm_domain.inspect_and_extract_pdf_text(blank_pdf)
    assert page_count == 18
    assert rm_domain.needs_pdf_ocr(text) is True

    batches = rm_domain.split_pdf_into_ocr_batches(blank_pdf)
    assert len(batches) == 3  # 8 + 8 + 2 pages
    for batch in batches:
        assert batch.startswith(b"%PDF-")

    too_many_pages_pdf = _make_blank_pdf_bytes(num_pages=101)
    with pytest.raises(errors.ReferenceMaterialExtractionError):
        rm_domain.split_pdf_into_ocr_batches(too_many_pages_pdf)


def test_select_grounding_material_full_text_and_deterministic_chunking() -> None:
    short_text = "Short reference material about amphibians and frogs."
    assert rm_domain.select_grounding_material(short_text, "frogs") == short_text

    filler = "Alpha beta gamma delta epsilon zeta eta theta. " * 100
    target_section = (
        "CRITICAL FACT: Mitochondria produce ATP through cellular respiration. "
    ) * 15
    long_text = (filler * 8) + "\n\n" + target_section + "\n\n" + (filler * 8)
    assert len(long_text) > 30_000

    selected = rm_domain.select_grounding_material(
        long_text,
        "How do mitochondria produce ATP during cellular respiration?",
        max_chars=30_000,
    )
    assert len(selected) <= 30_000
    assert "Mitochondria produce ATP through cellular respiration" in selected


def test_utf16_ooxml_doctype_and_fail_closed_magic_bytes() -> None:
    utf16_xml = (
        '<?xml version="1.0" encoding="UTF-16"?>'
        "<!DOCTYPE doc [<!ENTITY xxe 'boom'>]>"
        "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
        "<w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>"
    ).encode("utf-16")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", utf16_xml)
    with pytest.raises(errors.ReferenceMaterialExtractionError):
        rm_domain.extract_docx_text(buf.getvalue())

    with pytest.raises(errors.ReferenceMaterialExtractionError):
        rm_domain.validate_magic_bytes("application/x-unknown-type", b"anything")

