"""Explicit read-only commands for files on the Windows desktop gateway."""
import codecs
import ctypes
import io
import os
import re
import zipfile
from itertools import islice
from pathlib import Path


COMMAND = re.compile(r'(read file|read bytes|list folder)(?: page ([1-9]\d{0,5}))?\s+(.+)', re.I)
PAGE = 3000


def enabled():
    return (os.name == "nt" and os.getenv("ULTRON_PC_FILES") == "1"
            and os.getenv("ULTRON_BIND", "127.0.0.1") in ("127.0.0.1", "::1", "localhost"))


def local_path(raw):
    raw = raw.strip().strip('"').replace("/", "\\")
    if not re.fullmatch(r"[A-Za-z]:\\[^:]*", raw) or any(os.path.isreserved(part) if hasattr(os.path, "isreserved") else
            Path(part).is_reserved() for part in Path(raw).parts[1:]):
        raise ValueError("Use a full local drive path, such as D:\\Projects.")
    path = Path(raw)
    # Check each junction target before traversing onward, including mapped drives.
    for item in [*reversed(path.parents), path]:
        if ctypes.windll.kernel32.GetDriveTypeW(str(item.anchor)) not in (2, 3, 5, 6):
            raise ValueError("Choose a local drive.")
        if item.is_symlink() or os.path.isjunction(item):
            raise ValueError("Use the destination's local path for links and junctions.")
    return path


def text_parts(path, stream):
    ext = path.suffix.lower()
    if ext in (".docx", ".pptx", ".xlsx", ".pdf"):
        if path.stat().st_size > 64 * 1024**2:
            raise ValueError("Document extraction supports files up to 64 MiB. Use read bytes for this file.")
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(stream)
            if reader.is_encrypted:
                raise ValueError("Unlock this PDF before reading it.")
            for page in reader.pages:
                yield (page.extract_text() or "") + "\n"
            return
        with zipfile.ZipFile(stream) as archive:
            if sum(i.file_size for i in archive.infolist()) > 128 * 1024**2:
                raise ValueError("The expanded document exceeds the preview limit.")
            if ext != ".xlsx":
                from defusedxml.ElementTree import iterparse
                names = ["word/document.xml"] if ext == ".docx" else sorted(
                    (n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                    key=lambda n: int(re.search(r"(\d+)\.xml", n)[1]))
                for name in names:
                    with archive.open(name) as member:
                        for _, elem in iterparse(member, events=("end",)):
                            tag = elem.tag.split("}")[-1]
                            if tag == "t" and elem.text:
                                yield elem.text
                            elif tag == "p":
                                yield "\n"
                            elem.clear()
                return
        from openpyxl import load_workbook
        book = load_workbook(stream, read_only=True, data_only=False)
        try:
            for sheet in book:
                yield sheet.title + "\n"
                for row in sheet.values:
                    yield "\t".join("" if v is None else str(v) for v in row) + "\n"
        finally:
            book.close()
        return
    sample = stream.read(4096)
    stream.seek(0)
    encoding = "utf-8-sig"
    for mark, enc in ((codecs.BOM_UTF32_LE,"utf-32"), (codecs.BOM_UTF32_BE,"utf-32"),
                      (codecs.BOM_UTF16_LE,"utf-16"), (codecs.BOM_UTF16_BE,"utf-16")):
        if sample.startswith(mark):
            encoding = enc
            break
    if encoding == "utf-8-sig" and any(b < 32 and b not in (9,10,12,13) for b in sample):
        raise ValueError("This format has no text preview. Use read bytes and the same path for a hexadecimal view.")
    with io.TextIOWrapper(stream, encoding=encoding) as reader:
        while chunk := reader.read(PAGE):
            yield chunk


def preview(match):
    operation, page, raw = match.groups()
    page = int(page or 1)
    path = local_path(raw)
    if operation.lower() == "list folder":
        with os.scandir(path) as entries:
            names = [entry.name for entry in islice(entries, (page-1)*60, page*60+1)]
        return "\n".join(names[:60]) + ("\nMore entries on the next page." if len(names)>60 else "") or "No entries on this page."
    if not path.is_file():
        raise ValueError("Choose an existing regular file.")
    with path.open("rb") as stream:
        if operation.lower() == "read bytes":
            stream.seek((page-1)*256)
            return stream.read(256).hex(" ") or "No bytes on this page."
        skip = (page-1)*PAGE
        output = ""
        parts = text_parts(path, stream)
        try:
            for part in parts:
                if skip >= len(part):
                    skip -= len(part)
                    continue
                output += part[skip:skip+PAGE+1-len(output)]
                skip = 0
                if len(output) > PAGE:
                    break
        finally:
            parts.close()
        return output[:PAGE] + ("\nMore text on the next page." if len(output)>PAGE else "") if output.strip() else "No readable text on this page."
