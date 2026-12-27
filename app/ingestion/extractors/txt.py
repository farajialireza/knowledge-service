"""Plain-text extraction using only the Python standard library.

UTF-8 and BOM-marked UTF-16/32 files are decoded explicitly. Legacy
single-byte files fall back to ISO-8859-1 so every byte remains representable
and extraction does not silently fail.
"""
from pathlib import Path

from app.ingestion.models import Block, ExtractedDocument


def _decode(data: bytes) -> str:
    if data.startswith(b"\xff\xfe\x00\x00"):
        return data.decode("utf-32")
    if data.startswith(b"\x00\x00\xfe\xff"):
        return data.decode("utf-32")
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("iso-8859-1")


def extract_txt(path: Path) -> ExtractedDocument:
    text = _decode(path.read_bytes())
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return ExtractedDocument(blocks=[])
    return ExtractedDocument(blocks=[Block(kind="paragraph", text=text)])
