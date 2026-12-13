"""Domain logic for Reference Materials: validation, safe parsing, and grounding."""

from __future__ import annotations

import html.parser
import io
import math
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from xml.parsers import expat

import pypdf
from unidecode import unidecode

from api import errors

MAX_DYNAMIC_REFERENCE_MATERIAL_LENGTH = 30_000
MAX_STORED_EXTRACTED_TEXT_LENGTH = 500_000
MAX_MANUAL_TEXT_LENGTH = 200_000
MIN_NON_WS_TEXT_CHARS = 10
MIN_PDF_TEXT_CHARS_FOR_NON_SCANNED = 40

SYNC_TEXT_PDF_MAX_BYTES = 15 * 1024 * 1024
PDF_TEXT_MAX_PAGES = 1_000
OCR_PDF_MAX_PAGES = 100
OCR_PDF_BATCH_PAGES = 8
OCR_PDF_BATCH_MAX_BYTES = 10 * 1024 * 1024
MAX_MEDIA_DURATION_SECONDS = 30 * 60

_MAX_ZIP_ENTRIES = 500
_MAX_ZIP_DECOMPRESSED_BYTES = 50 * 1024 * 1024
_CHUNK_READ_SIZE = 64 * 1024

_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)
_PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)

EXTENSION_TO_CANONICAL_MIME: dict[str, str] = {
    "txt": "text/plain",
    "md": "text/markdown",
    "html": "text/html",
    "htm": "text/html",
    "docx": _DOCX_MIME,
    "pptx": _PPTX_MIME,
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "ogg": "audio/ogg",
    "flac": "audio/flac",
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mov": "video/quicktime",
}

MIME_ALIAS_TO_CANONICAL: dict[str, str] = {
    "text/plain": "text/plain",
    "text/markdown": "text/markdown",
    "text/x-markdown": "text/markdown",
    "text/html": "text/html",
    _DOCX_MIME: _DOCX_MIME,
    _PPTX_MIME: _PPTX_MIME,
    "application/pdf": "application/pdf",
    "image/png": "image/png",
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/webp": "image/webp",
    "audio/mpeg": "audio/mpeg",
    "audio/mp3": "audio/mpeg",
    "audio/wav": "audio/wav",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/mp4": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/ogg": "audio/ogg",
    "audio/flac": "audio/flac",
    "audio/x-flac": "audio/flac",
    "video/mp4": "video/mp4",
    "video/webm": "video/webm",
    "video/quicktime": "video/quicktime",
}

MAX_SIZE_BY_MIME: dict[str, int] = {
    "text/plain": 10 * 1024 * 1024,
    "text/markdown": 10 * 1024 * 1024,
    "text/html": 10 * 1024 * 1024,
    _DOCX_MIME: 25 * 1024 * 1024,
    _PPTX_MIME: 25 * 1024 * 1024,
    "application/pdf": 50 * 1024 * 1024,
    "image/png": 14 * 1024 * 1024,
    "image/jpeg": 14 * 1024 * 1024,
    "image/webp": 14 * 1024 * 1024,
    "audio/mpeg": 50 * 1024 * 1024,
    "audio/wav": 50 * 1024 * 1024,
    "audio/mp4": 50 * 1024 * 1024,
    "audio/ogg": 50 * 1024 * 1024,
    "audio/flac": 50 * 1024 * 1024,
    "video/mp4": 250 * 1024 * 1024,
    "video/webm": 250 * 1024 * 1024,
    "video/quicktime": 250 * 1024 * 1024,
}

SYNC_EXTRACTION_MIMES: frozenset[str] = frozenset(
    {
        "text/plain",
        "text/markdown",
        "text/html",
        _DOCX_MIME,
        _PPTX_MIME,
    }
)

IMAGE_OCR_MIMES: frozenset[str] = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/webp",
    }
)

ATTACHMENT_ONLY_VIEW_MIMES: frozenset[str] = frozenset(
    {
        "text/plain",
        "text/markdown",
        "text/html",
        _DOCX_MIME,
        _PPTX_MIME,
    }
)

_GENERIC_BROWSER_MIMES: frozenset[str] = frozenset({"", "application/octet-stream"})
_XML_FORBIDDEN_RE = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")


def normalize_upload_mime(
    filename: str, raw_content_type: str | None
) -> tuple[str, str]:
    """Resolve and validate (extension, canonical_mime) from filename + browser MIME."""
    base = os.path.basename((filename or "").replace("\\", "/")).strip()
    if "." not in base:
        raise errors.UnsupportedReferenceMaterialFormat(
            "File must include a supported extension."
        )
    ext = base.rsplit(".", 1)[-1].lower().strip()
    expected_mime = EXTENSION_TO_CANONICAL_MIME.get(ext)
    if expected_mime is None:
        raise errors.UnsupportedReferenceMaterialFormat(
            f"Unsupported file extension '.{ext}'."
        )

    cleaned_raw = (raw_content_type or "").split(";", 1)[0].strip().lower()
    if cleaned_raw in _GENERIC_BROWSER_MIMES:
        return ext, expected_mime

    canonical_from_raw = MIME_ALIAS_TO_CANONICAL.get(cleaned_raw)
    if canonical_from_raw is None:
        raise errors.UnsupportedReferenceMaterialFormat(
            f"Unsupported content type '{cleaned_raw}'."
        )
    if canonical_from_raw != expected_mime:
        raise errors.UnsupportedReferenceMaterialFormat(
            f"File extension '.{ext}' does not match content type '{cleaned_raw}'."
        )
    return ext, expected_mime


def validate_upload_size(canonical_mime: str, size_bytes: int) -> None:
    """Validate upload byte size against per-MIME cap."""
    max_bytes = MAX_SIZE_BY_MIME.get(canonical_mime)
    if max_bytes is None:
        raise errors.UnsupportedReferenceMaterialFormat()
    if size_bytes <= 0:
        raise errors.ReferenceMaterialExtractionError("Uploaded file is empty.")
    if size_bytes > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        raise errors.ReferenceMaterialTooLarge(
            f"File exceeds the {max_mb} MB limit for {canonical_mime}."
        )


def sanitize_disposition_filename(filename: str) -> str:
    """Return strict ASCII Content-Disposition filename safe from header injection."""
    base = os.path.basename((filename or "").replace("\\", "/")).strip()
    ascii_name = unidecode(base)
    cleaned = _SAFE_FILENAME_RE.sub("_", ascii_name).strip("._")
    if not cleaned:
        return "reference_material"
    return cleaned[:120]


def _is_valid_mp3_prefix(prefix: bytes) -> bool:
    return prefix.startswith(b"ID3") or (
        len(prefix) >= 2 and prefix[0] == 0xFF and (prefix[1] & 0xE0) == 0xE0
    )


def _is_valid_mp4_prefix(prefix: bytes) -> bool:
    return len(prefix) >= 8 and prefix[4:8] in {b"ftyp", b"moov", b"mdat", b"wide"}


def _check_magic_predicate(canonical_mime: str, prefix: bytes) -> tuple[bool, str]:
    checks: dict[str, tuple[bool, str]] = {
        "application/pdf": (
            prefix.lstrip().startswith(b"%PDF-"),
            "File content does not match PDF format.",
        ),
        "image/png": (
            prefix.startswith(b"\x89PNG\r\n\x1a\n"),
            "File content does not match PNG format.",
        ),
        "image/jpeg": (
            prefix.startswith(b"\xff\xd8\xff"),
            "File content does not match JPEG format.",
        ),
        "image/webp": (
            len(prefix) >= 12 and prefix[:4] == b"RIFF" and prefix[8:12] == b"WEBP",
            "File content does not match WEBP format.",
        ),
        _DOCX_MIME: (
            prefix.startswith(b"PK\x03\x04"),
            "File content is not a valid Office OOXML archive.",
        ),
        _PPTX_MIME: (
            prefix.startswith(b"PK\x03\x04"),
            "File content is not a valid Office OOXML archive.",
        ),
        "text/plain": (
            b"\x00" not in prefix[:1024],
            "Binary file content cannot be parsed as text.",
        ),
        "text/markdown": (
            b"\x00" not in prefix[:1024],
            "Binary file content cannot be parsed as text.",
        ),
        "text/html": (
            b"\x00" not in prefix[:1024],
            "Binary file content cannot be parsed as text.",
        ),
        "audio/wav": (
            len(prefix) >= 12 and prefix[:4] == b"RIFF" and prefix[8:12] == b"WAVE",
            "File content does not match WAV audio format.",
        ),
        "audio/flac": (
            prefix.startswith(b"fLaC"),
            "File content does not match FLAC audio format.",
        ),
        "audio/ogg": (
            prefix.startswith(b"OggS"),
            "File content does not match OGG audio format.",
        ),
        "video/webm": (
            prefix.startswith(b"\x1a\x45\xdf\xa3"),
            "File content does not match WebM format.",
        ),
        "video/mp4": (
            _is_valid_mp4_prefix(prefix),
            "File content does not match MP4/MOV container format.",
        ),
        "video/quicktime": (
            _is_valid_mp4_prefix(prefix),
            "File content does not match MP4/MOV container format.",
        ),
        "audio/mp4": (
            _is_valid_mp4_prefix(prefix),
            "File content does not match MP4/MOV container format.",
        ),
        "audio/mpeg": (
            _is_valid_mp3_prefix(prefix),
            "File content does not match MP3 audio format.",
        ),
    }
    return checks.get(canonical_mime, (False, "Unsupported file format."))


def validate_magic_bytes(canonical_mime: str, prefix: bytes) -> None:
    """Verify leading file signature matches the declared canonical MIME type."""
    if not prefix:
        raise errors.ReferenceMaterialExtractionError("Uploaded file is empty.")
    ok, error_msg = _check_magic_predicate(canonical_mime, prefix)
    if not ok:
        raise errors.ReferenceMaterialExtractionError(error_msg)


def sanitize_extracted_text(text: str) -> str:
    """Strip NUL characters, normalize whitespace, and enforce stored ceiling."""
    cleaned = (text or "").replace("\x00", "")
    cleaned = re.sub(r"\r\n?", "\n", cleaned)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if len(cleaned) > MAX_STORED_EXTRACTED_TEXT_LENGTH:
        cleaned = cleaned[:MAX_STORED_EXTRACTED_TEXT_LENGTH].strip()
    return cleaned


def extract_plain_text(raw_bytes: bytes) -> str:
    """Decode UTF-8/Latin-1 plain text or Markdown safely."""
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        decoded = raw_bytes.decode("latin-1", errors="replace")
    return sanitize_extracted_text(decoded)


class _SafeHTMLTextExtractor(html.parser.HTMLParser):
    """HTML-to-text parser that discards <script>, <style>, and <noscript> content."""

    _SKIP_TAGS: frozenset[str] = frozenset({"script", "style", "noscript", "svg"})
    _BLOCK_TAGS: frozenset[str] = frozenset(
        {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        lower = tag.lower()
        if lower in self._SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and lower in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and lower in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        return sanitize_extracted_text(" ".join(self._parts))


def extract_html_text(raw_bytes: bytes) -> str:
    """Extract clean plain text from HTML while dropping scripts and styles."""
    decoded = raw_bytes.decode("utf-8", errors="replace")
    parser = _SafeHTMLTextExtractor()
    parser.feed(decoded)
    parser.close()
    return parser.get_text()


def _reject_xml_entities(xml_bytes: bytes) -> None:
    """Reject DOCTYPE/ENTITY declarations across all encodings (incl. UTF-16/32)."""
    if _XML_FORBIDDEN_RE.search(xml_bytes):
        raise errors.ReferenceMaterialExtractionError(
            "XML entity declarations are not permitted in uploaded documents."
        )
    parser = expat.ParserCreate()

    def _forbid(*_args: object) -> None:
        raise errors.ReferenceMaterialExtractionError(
            "XML entity declarations are not permitted in uploaded documents."
        )

    parser.StartDoctypeDeclHandler = _forbid
    parser.EntityDeclHandler = _forbid
    parser.UnparsedEntityDeclHandler = _forbid
    parser.ExternalEntityRefHandler = lambda *_args: 0
    try:
        parser.Parse(xml_bytes, True)
    except expat.ExpatError as exc:
        raise errors.ReferenceMaterialExtractionError(
            "Failed to parse XML content in uploaded document."
        ) from exc


def _safe_read_zip_xml_entries(
    raw_bytes: bytes,
    entry_predicate: re.Pattern[str],
) -> list[tuple[str, bytes]]:
    """Read matching XML entries from an OOXML ZIP with bomb and XXE protections."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise errors.ReferenceMaterialExtractionError(
            "Uploaded Office file is corrupted or not a valid ZIP archive."
        ) from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > _MAX_ZIP_ENTRIES:
            raise errors.ReferenceMaterialExtractionError(
                "Uploaded Office archive exceeds maximum entry count."
            )

        total_uncompressed = 0
        matched: list[tuple[str, bytes]] = []
        for info in infos:
            if info.is_dir():
                continue
            normalized_name = info.filename.replace("\\", "/")
            if normalized_name.startswith("/") or ".." in normalized_name.split("/"):
                raise errors.ReferenceMaterialExtractionError(
                    "Uploaded Office archive contains an invalid path."
                )
            if info.file_size > _MAX_ZIP_DECOMPRESSED_BYTES:
                raise errors.ReferenceMaterialExtractionError(
                    "Uploaded Office archive exceeds maximum uncompressed size."
                )
            if not entry_predicate.fullmatch(normalized_name):
                continue

            chunks: list[bytes] = []
            with zf.open(info, "r") as stream:
                while True:
                    chunk = stream.read(_CHUNK_READ_SIZE)
                    if not chunk:
                        break
                    total_uncompressed += len(chunk)
                    if total_uncompressed > _MAX_ZIP_DECOMPRESSED_BYTES:
                        raise errors.ReferenceMaterialExtractionError(
                            "Uploaded Office archive exceeds maximum uncompressed size."
                        )
                    chunks.append(chunk)
            xml_bytes = b"".join(chunks)
            _reject_xml_entities(xml_bytes)
            matched.append((normalized_name, xml_bytes))
        return matched


def _extract_xml_text_nodes(xml_bytes: bytes, tag_suffix: str) -> str:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise errors.ReferenceMaterialExtractionError(
            "Failed to parse XML content in uploaded document."
        ) from exc

    lines: list[str] = []
    current_para: list[str] = []
    for elem in root.iter():
        if elem.tag.endswith("}p"):
            if current_para:
                lines.append("".join(current_para).strip())
                current_para = []
        elif elem.tag.endswith(tag_suffix) and elem.text:
            current_para.append(elem.text)
    if current_para:
        lines.append("".join(current_para).strip())
    return "\n".join(line for line in lines if line)


_DOCX_XML_RE = re.compile(r"^word/(?:document|header\d+|footer\d+)\.xml$")
_PPTX_XML_RE = re.compile(r"^ppt/(?:slides/slide|notesSlides/notesSlide)\d+\.xml$")


def _slide_sort_key(item: tuple[str, bytes]) -> tuple[int, int, str]:
    name = item[0]
    match = re.search(r"(\d+)\.xml$", name)
    num = int(match.group(1)) if match else 0
    priority = 0 if name.startswith("ppt/slides/") else 1
    return (priority, num, name)


def extract_docx_text(raw_bytes: bytes) -> str:
    """Safely extract text from a .docx OOXML document."""
    entries = _safe_read_zip_xml_entries(raw_bytes, _DOCX_XML_RE)
    if not entries:
        raise errors.ReferenceMaterialExtractionError(
            "No readable document XML found in DOCX file."
        )
    entries.sort(
        key=lambda pair: (0 if pair[0] == "word/document.xml" else 1, pair[0])
    )
    parts = [_extract_xml_text_nodes(xml_bytes, "}t") for _, xml_bytes in entries]
    return sanitize_extracted_text("\n\n".join(p for p in parts if p))


def extract_pptx_text(raw_bytes: bytes) -> str:
    """Safely extract text from slides and notes of a .pptx OOXML deck."""
    entries = _safe_read_zip_xml_entries(raw_bytes, _PPTX_XML_RE)
    if not entries:
        raise errors.ReferenceMaterialExtractionError(
            "No readable slide XML found in PPTX file."
        )
    entries.sort(key=_slide_sort_key)
    parts = [_extract_xml_text_nodes(xml_bytes, "}t") for _, xml_bytes in entries]
    return sanitize_extracted_text("\n\n".join(p for p in parts if p))


def inspect_and_extract_pdf_text(raw_bytes: bytes) -> tuple[str, int]:
    """Extract text layer from PDF via pypdf; fail cleanly on encrypted PDFs."""
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise errors.ReferenceMaterialExtractionError(
            "Uploaded PDF is corrupted or unreadable."
        ) from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except Exception as exc:
            raise errors.ReferenceMaterialExtractionError(
                "Password-protected PDFs are not supported."
            ) from exc
        if not decrypted:
            raise errors.ReferenceMaterialExtractionError(
                "Password-protected PDFs are not supported."
            )

    page_count = len(reader.pages)
    if page_count == 0:
        raise errors.ReferenceMaterialExtractionError("Uploaded PDF has no pages.")
    if page_count > PDF_TEXT_MAX_PAGES:
        raise errors.ReferenceMaterialExtractionError(
            f"PDF exceeds the maximum limit of {PDF_TEXT_MAX_PAGES} pages."
        )

    pages_text: list[str] = []
    char_budget = MAX_STORED_EXTRACTED_TEXT_LENGTH + 10_000
    acc_chars = 0
    for page in reader.pages:
        try:
            page_str = page.extract_text() or ""
        except Exception:
            page_str = ""
        pages_text.append(page_str)
        acc_chars += len(page_str)
        if acc_chars >= char_budget:
            break
    return sanitize_extracted_text("\n\n".join(pages_text)), page_count


def needs_pdf_ocr(extracted_text: str) -> bool:
    """Return True when extracted PDF text is below the non-scanned threshold."""
    non_ws_len = len(re.sub(r"\s+", "", extracted_text or ""))
    return non_ws_len < MIN_PDF_TEXT_CHARS_FOR_NON_SCANNED


def split_pdf_into_ocr_batches(
    raw_bytes: bytes,
    *,
    max_pages_per_batch: int = OCR_PDF_BATCH_PAGES,
    max_batch_bytes: int = OCR_PDF_BATCH_MAX_BYTES,
    max_total_pages: int = OCR_PDF_MAX_PAGES,
) -> list[bytes]:
    """Split a scanned PDF into bounded PDF byte batches safe for Gemini inlineData."""
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise errors.ReferenceMaterialExtractionError(
            "Uploaded PDF is corrupted or unreadable."
        ) from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except Exception as exc:
            raise errors.ReferenceMaterialExtractionError(
                "Password-protected PDFs are not supported."
            ) from exc
        if not decrypted:
            raise errors.ReferenceMaterialExtractionError(
                "Password-protected PDFs are not supported."
            )

    total_pages = len(reader.pages)
    if total_pages == 0:
        raise errors.ReferenceMaterialExtractionError("Uploaded PDF has no pages.")
    if total_pages > max_total_pages:
        raise errors.ReferenceMaterialExtractionError(
            f"Scanned PDF exceeds the OCR limit of {max_total_pages} pages."
        )

    batches: list[bytes] = []
    idx = 0
    while idx < total_pages:
        end = min(idx + max_pages_per_batch, total_pages)
        # Shrink batch page count if serialized chunk exceeds max_batch_bytes.
        while end > idx:
            writer = pypdf.PdfWriter()
            for page_num in range(idx, end):
                writer.add_page(reader.pages[page_num])
            buf = io.BytesIO()
            writer.write(buf)
            batch_bytes = buf.getvalue()
            if len(batch_bytes) <= max_batch_bytes or end - idx == 1:
                if len(batch_bytes) > max_batch_bytes:
                    raise errors.ReferenceMaterialExtractionError(
                        "A single scanned PDF page exceeds the 10 MB OCR batch limit."
                    )
                batches.append(batch_bytes)
                idx = end
                break
            end = idx + max(1, (end - idx) // 2)
    return batches


def extract_sync_document_text(canonical_mime: str, raw_bytes: bytes) -> str:
    """Dispatch synchronous text extraction for TXT/MD/HTML/DOCX/PPTX."""
    if canonical_mime in {"text/plain", "text/markdown"}:
        return extract_plain_text(raw_bytes)
    if canonical_mime == "text/html":
        return extract_html_text(raw_bytes)
    if canonical_mime == _DOCX_MIME:
        return extract_docx_text(raw_bytes)
    if canonical_mime == _PPTX_MIME:
        return extract_pptx_text(raw_bytes)
    raise errors.UnsupportedReferenceMaterialFormat()


def _tokenize_for_scoring(text: str) -> list[str]:
    return _TOKEN_RE.findall(unidecode((text or "").lower()))


def _split_overlapping_chunks(
    text: str, chunk_size: int, overlap: int
) -> list[tuple[int, str]]:
    chunks: list[tuple[int, str]] = []
    step = max(1, chunk_size - overlap)
    start = 0
    idx = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append((idx, text[start:end]))
        if end >= len(text):
            break
        start += step
        idx += 1
    return chunks


def _rank_chunks_by_query(
    chunks: list[tuple[int, str]],
    query_tokens: set[str],
    max_chunks: int,
) -> list[tuple[int, str]]:
    doc_freq: Counter[str] = Counter()
    chunk_counters: list[Counter[str]] = []
    for _, chunk_text in chunks:
        counts = Counter(_tokenize_for_scoring(chunk_text))
        chunk_counters.append(counts)
        for token in counts:
            if token in query_tokens:
                doc_freq[token] += 1

    total_chunks = len(chunks)
    scored: list[tuple[float, int, str]] = []
    for (chunk_idx, chunk_text), counts in zip(chunks, chunk_counters, strict=True):
        score = sum(
            (1.0 + math.log(counts[token]))
            * (math.log((total_chunks + 1) / (doc_freq[token] + 1)) + 1.0)
            for token in query_tokens
            if counts.get(token, 0) > 0
        )
        scored.append((score, chunk_idx, chunk_text))

    scored.sort(key=lambda item: (-item[0], item[1]))
    top_items = scored[:max_chunks]
    return sorted(
        [(chunk_idx, chunk_text) for _, chunk_idx, chunk_text in top_items],
        key=lambda item: item[0],
    )


def select_grounding_material(
    extracted_text: str,
    query_text: str | None = None,
    *,
    max_chars: int = MAX_DYNAMIC_REFERENCE_MATERIAL_LENGTH,
    chunk_size: int = 2_000,
    overlap: int = 200,
) -> str:
    """Return full text if within budget, else deterministic top relevant chunks."""
    cleaned = (extracted_text or "").strip()
    if len(cleaned) <= max_chars:
        return cleaned

    chunks = _split_overlapping_chunks(cleaned, chunk_size, overlap)
    query_tokens = set(_tokenize_for_scoring(query_text or ""))
    max_chunks = max(1, max_chars // (chunk_size + 2))

    if not query_tokens:
        if len(chunks) <= max_chunks:
            chosen = chunks
        else:
            stride = len(chunks) / max_chunks
            chosen = [chunks[int(i * stride)] for i in range(max_chunks)]
    else:
        chosen = _rank_chunks_by_query(chunks, query_tokens, max_chunks)

    assembled: list[str] = []
    total_len = 0
    for _, chunk_text in chosen:
        sep_len = 2 if assembled else 0
        if total_len + sep_len + len(chunk_text) > max_chars:
            remaining = max_chars - total_len - sep_len
            if remaining > 100:
                assembled.append(chunk_text[:remaining])
            break
        assembled.append(chunk_text)
        total_len += sep_len + len(chunk_text)
    return "\n\n".join(assembled)
