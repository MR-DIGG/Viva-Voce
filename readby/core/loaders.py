"""Open any supported audiobook or ebook and return a :class:`Book`.

Audio:  M4B / M4A (with embedded chapters), MP3, AAC, OGG/Opus, FLAC, WAV, WMA,
        or a folder of audio files (each file becomes a chapter, natural sort).
Text:   EPUB, Kindle (AZW3 / AZW / MOBI, DRM-free only), TXT, Markdown, HTML,
        PDF, DOCX — read aloud by a voice.
"""

from __future__ import annotations

import re
from pathlib import Path

from readby.core import ffmpeg
from readby.core.book import AUDIO_EXTS, TEXT_EXTS, Book, Chapter, clean_text


class UnsupportedFormat(ValueError):
    pass


def open_book(path: str | Path) -> Book:
    path = Path(path)
    if path.is_dir():
        return load_audio_folder(path)
    ext = path.suffix.lower()
    if ext in AUDIO_EXTS:
        return load_audio_file(path)
    loader = {
        ".epub": load_epub,
        ".azw3": load_kindle, ".azw": load_kindle, ".mobi": load_kindle,
        ".txt": load_plain, ".md": load_plain, ".markdown": load_plain,
        ".html": load_html, ".htm": load_html, ".xhtml": load_html,
        ".pdf": load_pdf,
        ".docx": load_docx,
    }.get(ext)
    if loader is None:
        raise UnsupportedFormat(f"'{ext}' files are not supported yet.")
    book = loader(path)
    book.chapters = [c for c in book.chapters if c.text.strip()]
    if not book.chapters:
        raise UnsupportedFormat("No readable text was found in this file.")
    return book


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


# --------------------------------------------------------------------------- audio

def _cover_from_media(path: Path) -> bytes | None:
    try:
        proc = ffmpeg.run(["-i", str(path), "-an", "-frames:v", "1", "-f", "image2pipe",
                           "-vcodec", "png", "-"], check=False)
        return proc.stdout or None
    except ffmpeg.FFmpegError:
        return None


def load_audio_file(path: Path) -> Book:
    info = ffmpeg.probe(path)
    if not info.has_audio:
        raise UnsupportedFormat(f"{path.name} has no audio stream.")
    if info.chapters:
        chapters = [Chapter(c.title, file=path, start=c.start, end=c.end or info.duration)
                    for c in info.chapters]
    else:
        chapters = [Chapter(info.title or path.stem, file=path, start=0.0, end=info.duration)]
    return Book(path=path, title=info.album or info.title or path.stem, author=info.artist,
                kind="audio", chapters=chapters, cover=_cover_from_media(path))


def load_audio_folder(folder: Path) -> Book:
    files = sorted((p for p in folder.iterdir() if p.suffix.lower() in AUDIO_EXTS),
                   key=lambda p: natural_key(p.name))
    if not files:
        raise UnsupportedFormat("This folder has no audio files.")
    chapters: list[Chapter] = []
    author = album = ""
    for f in files:
        info = ffmpeg.probe(f)
        author = author or info.artist
        album = album or info.album
        if info.chapters and len(files) == 1:
            chapters += [Chapter(c.title, file=f, start=c.start, end=c.end) for c in info.chapters]
        else:
            chapters.append(Chapter(info.title or f.stem, file=f, start=0.0, end=info.duration))
    cover = None
    for name in ("cover.jpg", "cover.png", "folder.jpg", "folder.png"):
        if (folder / name).exists():
            cover = (folder / name).read_bytes()
            break
    return Book(path=folder, title=album or folder.name, author=author, kind="audio",
                chapters=chapters, cover=cover or _cover_from_media(files[0]))


# --------------------------------------------------------------------------- text

_HEADING = re.compile(
    r"^\s*(#{1,3}\s+.+"
    r"|(chapter|part|book|section)\s+([0-9]+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten"
    r"|eleven|twelve|[a-z]+teen|twenty[\w-]*|thirty[\w-]*)\b[^\n]{0,60}"
    r"|(prologue|epilogue|introduction|preface|afterword|foreword)\b[^\n]{0,60})\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def _split_by_headings(text: str, fallback_title: str) -> list[Chapter]:
    marks = list(_HEADING.finditer(text))
    if len(marks) < 2:
        return [Chapter(fallback_title, text=clean_text(text))]
    chapters = []
    if marks[0].start() > 200:
        chapters.append(Chapter("Opening", text=clean_text(text[: marks[0].start()])))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        title = m.group(0).strip().lstrip("#").strip()
        body = text[m.end():end]
        chapters.append(Chapter(title[:80], text=clean_text(title + ".\n\n" + body)))
    return chapters


def load_plain(path: Path) -> Book:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if path.suffix.lower() in (".md", ".markdown"):
        text = re.sub(r"[*_`>]+", "", text)
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return Book(path=path, title=path.stem, kind="text", chapters=_split_by_headings(text, path.stem))


def _html_to_text(html: bytes | str) -> tuple[str, str]:
    """Return (heading, text) for an HTML document."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "sup"]):
        tag.decompose()
    heading = ""
    h = soup.find(["h1", "h2", "h3"])
    if h:
        heading = h.get_text(" ", strip=True)
    for block in soup.find_all(["p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr"]):
        block.insert_after("\n\n")
    return heading, soup.get_text()


def load_html(path: Path) -> Book:
    heading, text = _html_to_text(path.read_bytes())
    return Book(path=path, title=heading or path.stem, kind="text",
                chapters=_split_by_headings(text, heading or path.stem))


def load_epub(path: Path) -> Book:
    import ebooklib
    from ebooklib import epub

    book = epub.read_epub(str(path), options={"ignore_ncx": True})
    title = (book.get_metadata("DC", "title") or [[path.stem]])[0][0]
    creators = book.get_metadata("DC", "creator")
    author = creators[0][0] if creators else ""

    # Map file names to table-of-contents titles where available.
    toc_titles: dict[str, str] = {}

    def walk(items):
        for it in items:
            if isinstance(it, tuple):
                walk([it[0]])
                walk(it[1])
            elif hasattr(it, "href"):
                toc_titles.setdefault(it.href.split("#")[0], it.title)
    walk(book.toc)

    chapters: list[Chapter] = []
    for idref, _ in book.spine:
        item = book.get_item_with_id(idref)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        heading, text = _html_to_text(item.get_content())
        text = clean_text(text)
        if len(text) < 40:          # blank pages, image-only pages
            continue
        name = toc_titles.get(item.get_name()) or heading or f"Section {len(chapters) + 1}"
        chapters.append(Chapter(name[:80], text=text))

    cover = None
    for item in book.get_items_of_type(ebooklib.ITEM_COVER):
        cover = item.get_content()
        break
    if cover is None:
        for item in book.get_items_of_type(ebooklib.ITEM_IMAGE):
            if "cover" in item.get_name().lower():
                cover = item.get_content()
                break
    return Book(path=path, title=title, author=author, kind="text", chapters=chapters, cover=cover)


def load_pdf(path: Path) -> Book:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = [(p.extract_text() or "") for p in reader.pages]
    meta = reader.metadata or {}
    title = (meta.get("/Title") or path.stem) if meta else path.stem
    author = (meta.get("/Author") or "") if meta else ""

    # Use top-level bookmarks as chapters when the PDF has them.
    starts: list[tuple[int, str]] = []
    try:
        for entry in reader.outline:
            if not isinstance(entry, list):
                starts.append((reader.get_destination_page_number(entry), entry.title))
    except Exception:  # noqa: BLE001 - malformed outlines are common
        starts = []
    starts = sorted({s for s in starts if s[0] is not None})
    if len(starts) >= 2:
        chapters = []
        for i, (pg, name) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else len(pages)
            chapters.append(Chapter(name[:80], text=clean_text("\n\n".join(pages[pg:end]))))
        if starts[0][0] > 0:
            chapters.insert(0, Chapter("Front matter", text=clean_text("\n\n".join(pages[: starts[0][0]]))))
    else:
        chapters = _split_by_headings("\n\n".join(pages), title)
        if len(chapters) == 1 and len(pages) > 12:   # no structure: 10-page sections
            chapters = [Chapter(f"Pages {i + 1}–{min(i + 10, len(pages))}",
                                text=clean_text("\n\n".join(pages[i:i + 10])))
                        for i in range(0, len(pages), 10)]
    return Book(path=path, title=str(title), author=str(author), kind="text", chapters=chapters)


def load_docx(path: Path) -> Book:
    try:
        import docx  # python-docx
    except ImportError as e:
        raise UnsupportedFormat("Reading .docx needs the 'python-docx' package (pip install python-docx).") from e
    doc = docx.Document(str(path))
    chapters: list[Chapter] = []
    title, buf = "Opening", []
    for para in doc.paragraphs:
        if para.style.name.lower().startswith(("heading", "title")) and para.text.strip():
            if buf:
                chapters.append(Chapter(title, text=clean_text("\n\n".join(buf))))
            title, buf = para.text.strip()[:80], [para.text.strip() + "."]
        elif para.text.strip():
            buf.append(para.text)
    if buf:
        chapters.append(Chapter(title, text=clean_text("\n\n".join(buf))))
    core_title = doc.core_properties.title or path.stem
    return Book(path=path, title=core_title, author=doc.core_properties.author or "",
                kind="text", chapters=chapters)


# --------------------------------------------------------------------------- Kindle

KINDLE_DRM_MESSAGE = (
    "This Kindle book is copy-protected (DRM), so Viva Voce can't open it.\n\n"
    "Viva Voce can read Kindle files that aren't locked, such as books from shops that "
    "sell DRM-free ebooks, free classics, or files you made yourself (for example with Calibre)."
)
KINDLE_KFX_MESSAGE = (
    "This is a newer Kindle format (KFX) that Viva Voce can't read.\n\n"
    "If the book isn't copy-protected, convert it to AZW3 or EPUB first (for example with "
    "Calibre), then open that file."
)


def kindle_problem(path: Path) -> str | None:
    """Return a friendly reason this Kindle file can't be read, or None if it looks fine."""
    import struct

    with open(path, "rb") as f:
        head = f.read(78)
        if head.startswith(b"\xeaDRMION\xee"):
            return KINDLE_DRM_MESSAGE                 # KFX with DRM
        if head.startswith(b"CONT") or head.startswith(b"PK"):
            return KINDLE_KFX_MESSAGE                 # KFX container / KFX-ZIP
        if len(head) < 78 or head[60:68] not in (b"BOOKMOBI", b"TEXtREAd"):
            return "This doesn't look like a Kindle book (AZW3 / AZW / MOBI), or the file is damaged."
        f.seek(78)
        (rec0,) = struct.unpack(">L", f.read(4))
        f.seek(rec0)
        palmdoc = f.read(16)
    if len(palmdoc) == 16 and struct.unpack(">H", palmdoc[12:14])[0] != 0:
        return KINDLE_DRM_MESSAGE                     # encryption type 1 or 2
    return None


def load_kindle(path: Path) -> Book:
    """Kindle AZW3 (KF8), AZW and MOBI. Unpacked with the `mobi` package (KindleUnpack)."""
    import contextlib
    import io
    import shutil

    problem = kindle_problem(path)
    if problem:
        raise UnsupportedFormat(problem)

    try:
        from loguru import logger
        logger.disable("mobi")                        # it logs every step at DEBUG
    except ImportError:
        pass
    import mobi

    try:
        with contextlib.redirect_stdout(io.StringIO()):     # KindleUnpack prints progress
            tempdir, out = mobi.extract(str(path))
    except Exception as e:  # noqa: BLE001
        if "encrypt" in str(e).lower():
            raise UnsupportedFormat(KINDLE_DRM_MESSAGE) from e
        raise UnsupportedFormat(f"This Kindle book couldn't be unpacked ({e}).") from e
    try:
        out = Path(out)
        if out.suffix.lower() == ".epub":             # AZW3 / KF8
            book = load_epub(out)
        elif out.suffix.lower() == ".pdf":            # Print Replica
            book = load_pdf(out)
        else:                                          # old-style MOBI
            book = _load_mobi7_html(out)
    finally:
        shutil.rmtree(tempdir, ignore_errors=True)    # our own temporary copy only
    book.chapters = [c for c in book.chapters if c.title.strip().lower() not in _TOC_TITLES]
    book.path = path
    if not book.title or book.title in (out.stem, "book"):
        book.title = path.stem
    return book


_TOC_TITLES = {"table of contents", "contents"}


def _load_mobi7_html(path: Path) -> Book:
    html = path.read_text(encoding="utf-8", errors="replace")
    title = author = ""
    opf = path.parent / "content.opf"
    if opf.exists():
        meta = opf.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"<dc:title[^>]*>(.*?)</dc:title>", meta, re.S)
        title = m.group(1).strip() if m else ""
        m = re.search(r"<dc:creator[^>]*>(.*?)</dc:creator>", meta, re.S)
        author = m.group(1).strip() if m else ""
    chapters: list[Chapter] = []
    for part in re.split(r"<mbp:pagebreak\s*/?>", html, flags=re.I):
        links = len(re.findall(r"href=[\"']?#filepos", part, re.I))
        heading, text = _html_to_text(part)
        if links >= 3 and len(text.strip()) < 80 * links:      # a contents list, not prose
            continue
        text = clean_text(text)
        first = text.split("\n", 1)[0].strip()
        name = heading or (first if len(first) <= 60 else "")
        if len(text) < 40 or name.lower() in _TOC_TITLES:
            continue
        chapters.append(Chapter((name or f"Section {len(chapters) + 1}")[:80], text=text))
    if len(chapters) <= 1:
        _, text = _html_to_text(html)
        chapters = _split_by_headings(text, title or path.stem)
    return Book(path=path, title=title, author=author, kind="text", chapters=chapters)
