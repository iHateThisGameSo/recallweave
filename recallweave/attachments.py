"""Read user-selected text documents without executing embedded content."""
import io
import os
from pathlib import Path
import resource
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib

TEXT_LIMIT = 48_000
DOCUMENT_LIMIT = 8 * 1024 * 1024
XML_LIMIT = 2 * 1024 * 1024
PDFTOTEXT = "/usr/bin/pdftotext"
TEXT_SIZE_ERROR = "The extracted attachment text exceeds 48 KB."
WORD_NAMESPACES = ("http://schemas.openxmlformats.org/wordprocessingml/2006/main",
                   "http://purl.oclc.org/ooxml/wordprocessingml/main")


class WordText:
    """Stream main-body paragraph text and basic line separators, omitting tracked deletions."""

    def __init__(self):
        self.prefix = ""
        self.stack = []
        self.parts = io.StringIO()
        self.byte_count = 0
        self.has_paragraph = False
        self.omitted = 0

    def add(self, text):
        self.byte_count += len(text.encode("utf-8"))
        if self.byte_count > TEXT_LIMIT:
            raise ValueError(TEXT_SIZE_ERROR)
        self.parts.write(text)

    def doctype(self, *_):
        raise ValueError("DOCX XML document types are unsupported.")

    def start(self, tag, attributes):
        if not self.stack:
            if tag not in {f"{{{ns}}}document" for ns in WORD_NAMESPACES}:
                raise ValueError("Unsupported DOCX document structure.")
            self.prefix = tag.removesuffix("document")
        if len(self.stack) >= 96:
            raise ValueError("DOCX XML nesting limit exceeded.")
        local = tag.removeprefix(self.prefix) if tag.startswith(self.prefix) else None
        self.stack.append(local)
        if local in ("del", "moveFrom"):
            self.omitted += 1
        if self.omitted or self.stack[1:2] != ["body"]:
            return
        if local == "p":
            if self.has_paragraph:
                self.add("\n")
            self.has_paragraph = True
        elif "p" in self.stack and local in ("br", "cr", "tab"):
            self.add("\t" if local == "tab" else "\n")

    def end(self, tag):
        if self.stack.pop() in ("del", "moveFrom"):
            self.omitted -= 1

    def data(self, text):
        if (not self.omitted and self.stack[1:2] == ["body"] and self.stack[-1:] == ["t"]
                and "p" in self.stack):
            self.add(text)

    def close(self):
        return self.parts.getvalue()


def _docx(data):
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 1024 or sum(e.file_size for e in entries) > 64 * 1024 * 1024:
                raise ValueError("DOCX exceeds the archive expansion limit.")
            matches = [e for e in entries if e.filename == "word/document.xml"]
            if len(matches) != 1:
                raise ValueError("DOCX has no unique main document.")
            main = matches[0]
            if (main.file_size > XML_LIMIT or main.flag_bits & 1
                    or main.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                raise ValueError("DOCX main document is too large, encrypted or unsupported.")
            parser = ET.XMLParser(target=WordText())
            with archive.open(main) as xml:
                size = 0
                while chunk := xml.read(16384):
                    size += len(chunk)
                    if size > XML_LIMIT:
                        raise ValueError("DOCX exceeds the XML expansion limit.")
                    parser.feed(chunk)
            return parser.close()
    except (BadZipFile, ET.ParseError, zlib.error, EOFError, LookupError, NotImplementedError, RuntimeError) as exc:
        raise ValueError("Unsupported, encrypted or damaged DOCX document.") from exc


def _pdf_worker():
    # Execute in a fresh interpreter so GTK never forks with a Python preexec_fn.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from recallweave.isolation import offline_worker
    offline_worker()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (TEXT_LIMIT + 1, TEXT_LIMIT + 1))
    os.execv(PDFTOTEXT, [PDFTOTEXT, "-enc", "UTF-8", "-nopgbrk", "-", "-"])


def _pdf(data):
    if not os.access(PDFTOTEXT, os.X_OK):
        raise ValueError("Install poppler-utils to attach a PDF, or attach its text as UTF-8.")
    # A regular anonymous temporary file allows the kernel to bound output even
    # if the converter emits a single very large line. No credential environment.
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--pdf"],
                                    cwd="/", env={"LANG": "C.UTF-8", "XDG_CACHE_HOME": "/dev/null"},
                                    input=data, stdout=output, stderr=subprocess.DEVNULL, timeout=6)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("PDF text extraction exceeded the time limit.") from exc
        if os.fstat(output.fileno()).st_size > TEXT_LIMIT:
            raise ValueError(TEXT_SIZE_ERROR)
        if result.returncode:
            raise ValueError("PDF could not be read within the limits. Check encryption and file integrity.")
        output.seek(0)
        text = output.read(TEXT_LIMIT + 1).decode("utf-8").strip()
    if not text:
        raise ValueError("PDF has no readable text layer. Attach an OCR text export.")
    return text


def _check_recording_archive(fd, info):
    archive = (Path.home() / "docs/gravacoes").resolve()
    opened = Path(os.readlink(f"/proc/self/fd/{fd}"))
    forbidden = "Files from the private recordings archive must stay in that archive."
    if opened.is_relative_to(archive):
        raise ValueError(forbidden)
    if info.st_nlink <= 1 or not archive.is_dir():
        return

    # An external hard link resolves to its own name. Match inode and device
    # against archive entries without opening or reading any archived document.
    def on_error(error):
        raise error
    try:
        for parent, _, names in os.walk(archive, onerror=on_error):
            for name in names:
                try:
                    entry = os.stat(os.path.join(parent, name), follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if os.path.samestat(info, entry):
                    raise ValueError(forbidden)
    except OSError as exc:
        raise ValueError("Could not verify the origin of this linked attachment.") from exc


def read_attachment(path):
    """Return a basename and bounded UTF-8 text for a regular local file."""
    path = Path(path)
    suffix = path.suffix.lower()
    from . import audio
    is_audio = suffix in audio.FORMATS
    limit = audio.BYTE_LIMIT if is_audio else DOCUMENT_LIMIT if suffix in (".pdf", ".docx") else TEXT_LIMIT
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Choose a regular local document.")
        _check_recording_archive(fd, info)
        if info.st_size > limit:
            if is_audio:
                raise ValueError("Audio files must be at most 24 MiB.")
            raise ValueError("PDF and DOCX input must be at most 8 MiB." if limit == DOCUMENT_LIMIT
                             else TEXT_SIZE_ERROR)
        with os.fdopen(fd, "rb", closefd=False) as source:
            data = source.read(limit + 1)
    finally:
        os.close(fd)
    if len(data) > limit:
        raise ValueError("Attachment grew beyond the input size limit.")
    if is_audio:
        text = audio.transcribe(data, suffix, TEXT_LIMIT)
    elif suffix == ".docx":
        text = _docx(data)
    elif suffix == ".pdf":
        text = _pdf(data)
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            raise ValueError("Choose a UTF-8 document, PDF, DOCX or supported audio clip.") from None
    if not text.strip() or "\0" in text:
        raise ValueError("Choose a nonempty document with readable text.")
    return {"name": path.name, "text": text}


if __name__ == "__main__" and sys.argv[1:] == ["--pdf"]:
    _pdf_worker()
