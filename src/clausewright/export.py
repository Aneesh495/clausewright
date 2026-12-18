"""Editable and printable renderers over one ordered draft projection."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import tempfile
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from docx import Document
from docx.shared import Pt, RGBColor
from pypdf import PdfReader
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from .model import DraftError

MX = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def rows(draft: dict) -> list[tuple[str, str]]:
    output = [
        ("title", draft["title"]),
        ("status", "DRAFT FOR REVIEW"),
        ("normal", f"Jurisdiction: {draft['jurisdiction'] or 'unconfirmed'}"),
        ("normal", f"Effective date: {draft['effective'] or 'unconfirmed'}"),
        ("normal", f"Document ID: {draft['document_id']}"),
        ("normal", f"Revision: {draft['revision_id']}"),
        ("normal", f"Packs: {draft['pack'] or 'unavailable'} / {draft['federal_pack'] or 'unavailable'}"),
        ("normal", f"Pack readiness: {draft['readiness']}"),
        ("heading", "Open issues"),
    ]
    output.extend(("normal", f"[{issue['code']}] {issue['message']}") for issue in draft["issues"])
    output.append(("heading", "Draft terms"))
    for item in draft["clauses"]:
        output.append(("heading", f"[{item['id']}] {item['title']}"))
        output.append(("normal", item["text"]))
        if item["sources"]:
            output.append(("note", "Reference IDs: " + ", ".join(item["sources"])))
    output.append(("heading", "Source references"))
    for source in draft["sources"]:
        output.extend([
            ("heading", f"[{source['id']}] {source['citation']}"),
            ("note", source["url"]),
            ("note", source["scope"]),
            ("note", f"Source observation: {source['observed']} / {source['revision']}"),
        ])
    return output


def docx_bytes(draft: dict) -> bytes:
    document = Document()
    props = document.core_properties
    props.title = draft["title"]
    props.author = "Clausewright"
    props.last_modified_by = "Clausewright"
    props.created = props.modified = datetime(2000, 1, 1, tzinfo=timezone.utc)
    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    style.font.color.rgb = RGBColor.from_string("20313B")
    for kind, text in rows(draft):
        if kind == "title":
            document.add_heading(text, 0)
        elif kind == "heading":
            document.add_heading(text, 2)
        else:
            run = document.add_paragraph().add_run(text)
            if kind in {"status", "note"}:
                run.font.size = Pt(9)
                run.font.color.rgb = RGBColor.from_string("6B5541")
                run.bold = kind == "status"
    rendered = BytesIO()
    document.save(rendered)
    stable = BytesIO()
    with ZipFile(rendered) as source, ZipFile(stable, "w", compression=ZIP_DEFLATED) as target:
        for name in sorted(source.namelist()):
            entry = ZipInfo(name)
            entry.compress_type = ZIP_DEFLATED
            target.writestr(entry, source.read(name))
    return stable.getvalue()


def pdf_bytes(draft: dict) -> bytes:
    rendered = BytesIO()
    pdf = Canvas(rendered, pagesize=letter, invariant=1, pageCompression=1)
    pdf.setTitle(draft["title"])
    pdf.setAuthor("Clausewright")
    font = "Clausewright"
    bold = font + "-Bold"
    if font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font, "Vera.ttf"))
        pdfmetrics.registerFont(TTFont(bold, "VeraBd.ttf"))
    y = 734
    width = 508
    for kind, original in rows(draft):
        face = bold if kind in {"title", "heading", "status"} else font
        text = re.sub(r"\s+", " ", original).strip()
        mapping = pdfmetrics.getFont(face).face.charToGlyph
        if any(not mapping.get(ord(char)) for char in text):
            raise DraftError("pdf-glyph", "PDF font lacks a character. DOCX and JSON preserve Unicode text.")
        size = {"title": 20, "heading": 12, "status": 10, "note": 9, "normal": 10}[kind]
        if kind in {"heading", "title"}:
            y -= 7
        for line in simpleSplit(text, face, size, width):
            if y < 52:
                pdf.showPage()
                y = 734
            line_width = pdfmetrics.stringWidth(line, face, size)
            pdf.setFont(face, min(size, size * width / max(line_width, 1)))
            pdf.setFillColor(HexColor("#624628" if kind in {"note", "status"} else "#20313b"))
            pdf.drawString(52, y, line)
            y -= size + 4
    pdf.save()
    return rendered.getvalue()


def render(draft: dict, kind: str) -> bytes:
    if kind == "json":
        return (json.dumps(draft, ensure_ascii=False, indent=2) + "\n").encode()
    if kind == "docx":
        return docx_bytes(draft)
    if kind == "pdf":
        return pdf_bytes(draft)
    raise DraftError("format", "Choose json, docx or pdf")


def export_bundle(draft: dict, path: Path) -> dict[str, str]:
    """Stage a complete export on the target filesystem before publishing it."""
    path = path.absolute()
    if path.exists():
        raise DraftError("export-exists", "Choose a new export directory")
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".clausewright-", dir=path.parent))
    try:
        manifest = {}
        for kind in ("json", "docx", "pdf"):
            name = f"draft.{kind}"
            content = render(draft, kind)
            stage.joinpath(name).write_bytes(content)
            manifest[name] = sha256(content).hexdigest()
        stage.joinpath("SHA256SUMS").write_text("".join(f"{checksum}  {name}\n"
                                                         for name, checksum in sorted(manifest.items())))
        stage.rename(path)
        return manifest
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def extract_docx(content: bytes) -> list[str]:
    with ZipFile(BytesIO(content)) as archive:
        entry = archive.getinfo("word/document.xml")
        if entry.file_size > 4 * 1024 * 1024:
            raise DraftError("docx-limit", "DOCX XML exceeds verification limit")
        document = ElementTree.fromstring(archive.read(entry))
    return ["".join(part.text or "" for part in p.iter(MX + "t"))
            for p in document.findall(f"{MX}body/{MX}p")]


def extract_pdf(content: bytes) -> str:
    reader = PdfReader(BytesIO(content), strict=True)
    if reader.is_encrypted or len(reader.pages) > 100:
        raise DraftError("pdf-limit", "PDF is encrypted or exceeds 100 pages")
    return "\n".join(page.extract_text() for page in reader.pages)
