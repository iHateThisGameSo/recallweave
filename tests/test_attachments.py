import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from recallweave import attachments as a


def document(xml, extra=None):
    data = io.BytesIO()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return data.getvalue()


def sample_pdf(text=None, pages=1):
    stream = (f"BT /F1 12 Tf 24 100 Td ({text}) Tj ET" if text else "10 10 30 30 re f").encode()
    records = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font "
               b"<< /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"]
    page_numbers = [3, *range(6, 6 + pages - 1)]
    kids = " ".join(f"{number} 0 R" for number in page_numbers)
    records[1] = f"<< /Type /Pages /Count {pages} /Kids [{kids}] >>".encode()
    records.extend([records[2]] * (pages - 1))
    size = len(records) + 1
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, record in enumerate(records, 1):
        offsets.append(len(out))
        out.extend(f"{number} 0 obj\n".encode() + record + b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {size}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        out.extend(f"{offset:010} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def read(self, name, data):
        path = self.folder / name
        path.write_bytes(data)
        return a.read_attachment(path)

    def test_plain_text_bounds_and_regular_files(self):
        self.assertEqual(self.read("roster.md", b"\xef\xbb\xbfEmber"), {"name": "roster.md", "text": "Ember"})
        with self.assertRaisesRegex(ValueError, "48 KB"):
            self.read("many.txt", b"x" * 48001)
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            self.read("legacy.doc", b"\xd0\xcf\x11\xe0")
        pipe = self.folder / "pipe.pdf"
        os.mkfifo(pipe)
        with self.assertRaisesRegex(ValueError, "regular"):
            a.read_attachment(pipe)

    def test_docx_extracts_body_paragraphs_and_tables_only(self):
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body><w:p><w:r><w:t>Proposal</w:t><w:tab/><w:t>37</w:t></w:r></w:p>'
               '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Ember</w:t><w:br/><w:t>Thursday</w:t>'
               '</w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>')
        got = self.read("Proposal.DOCX", document(xml, {"word/header1.xml": "Outside the body"}))
        self.assertEqual(got, {"name": "Proposal.DOCX", "text": "Proposal\t37\nEmber\nThursday"})

    def test_docx_limits_and_forbidden_doctype(self):
        with self.assertRaisesRegex(ValueError, "DOCX"):
            self.read("broken.docx", b"Hello")
        xml = '<?xml version="1.0"?><!DOCTYPE document><document/>'
        with self.assertRaisesRegex(ValueError, "DOCX"):
            self.read("doctype.docx", document(xml))
        with self.assertRaisesRegex(ValueError, "DOCX"):
            self.read("oversize.docx", document(b"x" * (a.XML_LIMIT + 1)))
        word = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        over = word + "<w:body><w:p><w:r><w:t>" + "é" * 24001 + "</w:t></w:r></w:p></w:body></w:document>"
        with self.assertRaisesRegex(ValueError, "48 KB"):
            self.read("large.docx", document(over))

    def test_missing_pdf_utility_fails_explicitly(self):
        with patch.object(a, "PDFTOTEXT", str(self.folder / "not-installed")):
            with self.assertRaisesRegex(ValueError, "poppler-utils"):
                self.read("proposal.pdf", sample_pdf("Ember team"))

    def test_pdf_text_or_known_missing_dependency(self):
        if not os.access(a.PDFTOTEXT, os.X_OK):
            with self.assertRaisesRegex(ValueError, "poppler-utils"):
                self.read("sample.pdf", sample_pdf("Fictional roster"))
            return
        result = self.read("sample.pdf", sample_pdf("Fictional roster"))
        self.assertEqual(result, {"name": "sample.pdf", "text": "Fictional roster"})
        with self.assertRaisesRegex(ValueError, "text layer"):
            self.read("drawing.pdf", sample_pdf())

        with self.assertRaisesRegex(ValueError, "48 KB"):
            self.read("many-pages.pdf", sample_pdf("Weekly synthetic meeting", pages=2400))
