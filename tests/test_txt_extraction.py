import tempfile
import unittest
from pathlib import Path

from app.ingestion.extractors import extract
from app.ingestion.extractors.txt import extract_txt
from app.ingestion.hashing import content_hash_of
from app.ingestion.normalize import normalize_document
from app.ingestion.validation import ALLOWED_TYPES, resolve_upload_type


class TxtExtractionTests(unittest.TestCase):
    def test_txt_is_allowed_and_dispatched(self) -> None:
        extension, mime_type = resolve_upload_type("notes.TXT")
        self.assertEqual(extension, ".txt")
        self.assertEqual(mime_type, "text/plain")
        self.assertEqual(ALLOWED_TYPES[".txt"], "text/plain")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "notes.txt"
            path.write_text("First line\r\nSecond line\n", encoding="utf-8")
            document = extract(path, mime_type)

        self.assertEqual(len(document.blocks), 1)
        self.assertEqual(document.blocks[0].kind, "paragraph")
        self.assertIn("First line", document.blocks[0].text)

    def test_utf16_bom_is_decoded_and_normalized_hash_is_stable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "notes.txt"
            path.write_text("سلام دنیا\n", encoding="utf-16")
            document = extract_txt(path)
            normalized = normalize_document(document)

        self.assertIn("سلام دنیا", normalized.blocks[0].text)
        self.assertEqual(len(content_hash_of(normalized)), 64)


if __name__ == "__main__":
    unittest.main()
