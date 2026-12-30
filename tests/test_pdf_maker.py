"""PDF files keep Vietnamese letters and run over as many pages as the text needs."""

import io
import unittest

from uap.artifact_export import export_artifact
from uap.file_maker import wanted_format


class PdfMakerTest(unittest.TestCase):
    def test_a_long_quote_keeps_every_line_and_letter(self):
        try:
            import fpdf  # noqa: F401
            from pypdf import PdfReader
        except ImportError:
            self.skipTest("PDF libraries are not installed")
        rows = "\n".join(f"| {i} | Bưởi da xanh số {i} | 35.000 |" for i in range(1, 121))
        text = f"Kính gửi **chị Nguyễn Thị Ước**\n\n| STT | Tên hàng | Đơn giá |\n|---|---|---|\n{rows}\n\n- Giữ giá đến hết 31/01 ✓"
        payload, media, name = export_artifact({"title": "Báo giá", "text": text}, "pdf")
        self.assertEqual((media, name), ("application/pdf", "Báo giá.pdf"))
        pages = PdfReader(io.BytesIO(payload)).pages
        self.assertGreater(len(pages), 2)
        words = " ".join(" ".join(page.extract_text() for page in pages).split())
        for part in ("Báo giá", "chị Nguyễn Thị Ước", "Bưởi da xanh số 1 ", "Bưởi da xanh số 120", "Giữ giá đến hết 31/01 ✓"):
            self.assertIn(part, words)
        self.assertNotIn("**", words)
        self.assertTrue(all("Đơn giá" in page.extract_text() for page in pages[:-1]))

    def test_a_pdf_can_be_asked_for_in_chat(self):
        self.assertEqual(wanted_format("Làm báo giá ra file PDF cho anh"), "pdf")
        self.assertIsNone(wanted_format("Tóm tắt file pdf này giúp anh"))
