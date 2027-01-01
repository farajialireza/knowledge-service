import tempfile
import unittest
from pathlib import Path

from app.ingestion.extractors import extract
from app.ingestion.validation import (
    ALLOWED_TYPES,
    resolve_text_ingestion_storage,
    resolve_upload_type,
)


class MarkdownAndTextIngestionTests(unittest.TestCase):
    def test_markdown_is_allowed_and_dispatched(self) -> None:
        extension, mime_type = resolve_upload_type("notes.MD")
        self.assertEqual(extension, ".md")
        self.assertEqual(mime_type, "text/markdown")
        self.assertEqual(ALLOWED_TYPES[".md"], "text/markdown")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "notes.md"
            path.write_text("# Heading\n\nFirst paragraph.\n", encoding="utf-8")
            document = extract(path, mime_type)

        self.assertEqual([block.kind for block in document.blocks], ["heading", "paragraph"])
        self.assertEqual(document.blocks[0].text, "Heading")
        self.assertEqual(document.blocks[0].level, 1)

    def test_direct_text_request_schema_accepts_text(self) -> None:
        from app.api.schemas import TextIngestionRequest

        request = TextIngestionRequest(text="Direct text", name="note.txt")
        self.assertEqual(request.text, "Direct text")

    def test_text_ingestion_storage_resolves_txt_and_md(self) -> None:
        self.assertEqual(resolve_text_ingestion_storage("note.txt"), (".txt", "text/plain"))
        self.assertEqual(resolve_text_ingestion_storage("note.md"), (".md", "text/markdown"))
        self.assertEqual(resolve_text_ingestion_storage("note"), (".txt", "text/plain"))


if __name__ == "__main__":
    unittest.main()
