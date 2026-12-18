import html
import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "pdfs_raw"
CHUNKS_RAW_DIR = ROOT / "chunks_raw"
CHUNKS_EDITED_DIR = ROOT / "chunks_edited"

SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".epub",
    ".txt",
    ".md",
    ".html",
    ".htm",
    ".xhtml",
    ".docx",
    ".fb2",
    ".rtf",
    ".mobi",
    ".azw3",
}

OBJETIVO = 20_000
MIN_CHARS = 16_000
MAX_CHARS = 24_000


class _HTMLTextExtractor(HTMLParser):
    """Convierte HTML/XHTML a texto plano respetando saltos de párrafo."""

    _SKIP_TAGS = {"script", "style", "head", "nav", "noscript"}
    _BLOCK_TAGS = {
        "p",
        "div",
        "br",
        "hr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "blockquote",
        "section",
        "article",
        "tr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and tag in self._BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and tag in self._BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self.parts.append(data)

    def get_text(self) -> str:
        return "".join(self.parts)


def html_to_text(raw_html: str) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(raw_html)
    parser.close()
    return html.unescape(parser.get_text())


def read_text_with_fallback(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "libro"


def parse_book_filename(stem: str) -> tuple[str, str | None, str | None]:
    parts = [p.strip() for p in stem.split("--") if p.strip()]
    title = parts[0].replace("_", " ").strip() if parts else stem
    author = parts[1].replace("_", " ").strip() if len(parts) >= 2 else None
    year = parts[2].strip() if len(parts) >= 3 else None
    return title, author, year


def clean_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def fetch_author_from_openlibrary(title: str) -> str:
    query = urllib.parse.urlencode({"title": title, "limit": 1})
    url = f"https://openlibrary.org/search.json?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "libros-txt-vol1/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            docs = data.get("docs") or []
            if docs and docs[0].get("author_name"):
                return ", ".join(docs[0]["author_name"][:2])
    except Exception:
        pass
    return "Desconocido"


def extract_pdf(path: Path) -> tuple[str, str]:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise SystemExit("Instala pypdf primero: pip install pypdf")

    reader = PdfReader(str(path))
    pages_text = [page.extract_text() or "" for page in reader.pages]
    meta = reader.metadata
    author = (getattr(meta, "author", None) or "").strip() if meta else ""
    return "\n\n".join(pages_text), author


def _resolve_zip_path(base_dir: str, href: str) -> str:
    clean_href = urllib.parse.unquote(href.split("#", 1)[0])
    combined = f"{base_dir}/{clean_href}" if base_dir else clean_href
    parts: list[str] = []
    for part in combined.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            if parts:
                parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def extract_epub(path: Path) -> tuple[str, str]:
    texts: list[str] = []
    author = ""

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        opf_path = ""

        if "META-INF/container.xml" in names:
            container = ET.fromstring(zf.read("META-INF/container.xml"))
            rootfile = container.find(".//{*}rootfile")
            if rootfile is not None:
                opf_path = rootfile.attrib.get("full-path", "")

        if not opf_path:
            opf_candidates = sorted(n for n in names if n.lower().endswith(".opf"))
            opf_path = opf_candidates[0] if opf_candidates else ""

        ordered_items: list[str] = []
        if opf_path and opf_path in names:
            opf_root = ET.fromstring(zf.read(opf_path))
            base_dir = opf_path.rsplit("/", 1)[0] if "/" in opf_path else ""

            creator = opf_root.find(".//{*}creator")
            if creator is not None and creator.text:
                author = creator.text.strip()

            manifest: dict[str, tuple[str, str]] = {}
            for item in opf_root.findall(".//{*}manifest/{*}item"):
                item_id = item.attrib.get("id", "")
                href = item.attrib.get("href", "")
                media = item.attrib.get("media-type", "")
                if item_id and href:
                    manifest[item_id] = (_resolve_zip_path(base_dir, href), media)

            for itemref in opf_root.findall(".//{*}spine/{*}itemref"):
                idref = itemref.attrib.get("idref", "")
                if idref in manifest:
                    item_path, media = manifest[idref]
                    if (
                        item_path in names
                        and ("html" in media or item_path.lower().endswith((".xhtml", ".html", ".htm")))
                    ):
                        ordered_items.append(item_path)

        if not ordered_items:
            ordered_items = sorted(
                n for n in names if n.lower().endswith((".xhtml", ".html", ".htm"))
            )

        for item_path in ordered_items:
            raw_html = zf.read(item_path).decode("utf-8", errors="replace")
            chunk = html_to_text(raw_html).strip()
            if chunk:
                texts.append(chunk)

    return "\n\n".join(texts), author


def extract_markdown(path: Path) -> tuple[str, str]:
    text = read_text_with_fallback(path)
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", text)
    text = re.sub(r"(?m)^\s*>\s?", "", text)
    text = re.sub(r"(\*\*|__|\*|_|`)", "", text)
    return text, ""


def extract_html(path: Path) -> tuple[str, str]:
    return html_to_text(read_text_with_fallback(path)), ""


def extract_docx(path: Path) -> tuple[str, str]:
    author = ""
    paragraphs: list[str] = []

    with zipfile.ZipFile(path, "r") as zf:
        if "docProps/core.xml" in zf.namelist():
            core = ET.fromstring(zf.read("docProps/core.xml"))
            creator = core.find(".//{*}creator")
            if creator is not None and creator.text:
                author = creator.text.strip()

        xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        for p in root.findall(".//{*}p"):
            texts = [t.text for t in p.findall(".//{*}t") if t.text]
            line = "".join(texts).strip()
            if line:
                paragraphs.append(line)

    return "\n\n".join(paragraphs), author


def extract_fb2(path: Path) -> tuple[str, str]:
    raw_xml = read_text_with_fallback(path)
    root = ET.fromstring(raw_xml)

    author_parts: list[str] = []
    author_node = root.find(".//{*}title-info/{*}author")
    if author_node is not None:
        for tag in ("first-name", "middle-name", "last-name"):
            el = author_node.find(f"{{*}}{tag}")
            if el is not None and el.text and el.text.strip():
                author_parts.append(el.text.strip())
    author = " ".join(author_parts)

    paragraphs: list[str] = []
    body = root.find(".//{*}body")
    if body is not None:
        for p in body.findall(".//{*}p"):
            text = "".join(p.itertext()).strip()
            if text:
                paragraphs.append(text)

    return "\n\n".join(paragraphs), author


def extract_via_calibre(path: Path) -> tuple[str, str]:
    converter = shutil.which("ebook-convert")
    if not converter:
        raise RuntimeError(
            f"Para convertir '{path.suffix}' instala Calibre (ebook-convert) "
            "o convierte el archivo a .epub/.txt primero."
        )
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_epub = Path(tmp_dir) / "converted.epub"
        subprocess.run(
            [converter, str(path), str(out_epub)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return extract_epub(out_epub)


def extract_rtf(path: Path) -> tuple[str, str]:
    if shutil.which("ebook-convert"):
        return extract_via_calibre(path)
    raw = read_text_with_fallback(path)
    raw = re.sub(r"\\par[d]?\b", "\n\n", raw)
    raw = re.sub(
        r"\\'[0-9a-fA-F]{2}",
        lambda m: bytes.fromhex(m.group(0)[2:]).decode("cp1252", errors="ignore"),
        raw,
    )
    raw = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", raw)
    raw = raw.replace("{", "").replace("}", "")
    return raw, ""


def extract_book(path: Path) -> tuple[str, str]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(path)
    if ext == ".epub":
        return extract_epub(path)
    if ext == ".txt":
        return read_text_with_fallback(path), ""
    if ext == ".md":
        return extract_markdown(path)
    if ext in {".html", ".htm", ".xhtml"}:
        return extract_html(path)
    if ext == ".docx":
        return extract_docx(path)
    if ext == ".fb2":
        return extract_fb2(path)
    if ext == ".rtf":
        return extract_rtf(path)
    if ext in {".mobi", ".azw3"}:
        return extract_via_calibre(path)
    raise RuntimeError(f"Formato no soportado: {ext}")


def detect_author(extracted_author: str, title: str) -> str:
    cleaned = extracted_author.strip()
    if cleaned and cleaned.lower() not in {"unknown", "desconocido", "anonimo", "anónimo"}:
        return cleaned
    return fetch_author_from_openlibrary(title)


def dividir_parrafo_largo(parrafo: str, max_chars: int) -> list[str]:
    trozos: list[str] = []
    texto = parrafo.strip()
    while len(texto) > max_chars:
        corte = texto.rfind(". ", 0, max_chars)
        if corte == -1 or corte < max_chars // 2:
            corte = texto.rfind(" ", 0, max_chars)
        if corte == -1:
            corte = max_chars
        else:
            corte += 1
        trozos.append(texto[:corte].strip())
        texto = texto[corte:].strip()
    if texto:
        trozos.append(texto)
    return trozos


def obtener_parrafos(texto: str) -> list[str]:
    bloques = [b.strip() for b in re.split(r"\n\s*\n+", texto) if b.strip()]
    if len(bloques) <= 2 and len(texto) > MAX_CHARS:
        bloques = [linea.strip() for linea in texto.split("\n") if linea.strip()]

    parrafos: list[str] = []
    for bloque in bloques:
        if len(bloque) > MAX_CHARS:
            parrafos.extend(dividir_parrafo_largo(bloque, MAX_CHARS))
        else:
            parrafos.append(bloque)
    return parrafos


def agrupar_en_partes(
    parrafos: list[str],
    min_chars: int = MIN_CHARS,
    objetivo: int = OBJETIVO,
    max_chars: int = MAX_CHARS,
) -> list[str]:
    partes: list[str] = []
    actual: list[str] = []
    largo_actual = 0

    for parrafo in parrafos:
        largo_p = len(parrafo)
        separador = 2 if actual else 0
        nuevo_largo = largo_actual + separador + largo_p

        if not actual:
            actual.append(parrafo)
            largo_actual = largo_p
        elif nuevo_largo <= max_chars:
            if (
                largo_actual >= min_chars
                and abs(largo_actual - objetivo) < abs(nuevo_largo - objetivo)
            ):
                partes.append("\n\n".join(actual))
                actual = [parrafo]
                largo_actual = largo_p
            else:
                actual.append(parrafo)
                largo_actual = nuevo_largo
        else:
            partes.append("\n\n".join(actual))
            actual = [parrafo]
            largo_actual = largo_p

    if actual:
        ultimo = "\n\n".join(actual)
        if partes and len(ultimo) < min_chars // 2:
            combinada = partes[-1] + "\n\n" + ultimo
            if len(combinada) <= max_chars:
                partes[-1] = combinada
            else:
                partes.append(ultimo)
        else:
            partes.append(ultimo)

    return partes


def procesar_libro(book_path: Path) -> None:
    title, filename_author, year = parse_book_filename(book_path.stem)

    slug_parts = [slugify(title)]
    if filename_author:
        slug_parts.append(slugify(filename_author))
    if year:
        slug_parts.append(slugify(year))
    slug = "--".join(slug_parts)

    print(f"Convirtiendo y dividiendo: {book_path.name} -> chunks_raw/{slug}/")
    try:
        raw_text, extracted_author = extract_book(book_path)
    except Exception as exc:
        print(f"  [ERROR] No se pudo procesar {book_path.name}: {exc}. No se borró.")
        return

    full_text = clean_text(raw_text)
    if not full_text:
        print(
            f"  [OMITIDO] No se extrajo texto de {book_path.name} "
            "(puede ser un archivo vacío o escaneado). No se borró."
        )
        return

    author = filename_author if filename_author else detect_author(extracted_author, title)
    parrafos = obtener_parrafos(full_text)
    partes = agrupar_en_partes(parrafos)

    raw_dir = CHUNKS_RAW_DIR / slug
    edited_dir = CHUNKS_EDITED_DIR / slug
    raw_dir.mkdir(parents=True, exist_ok=True)
    edited_dir.mkdir(parents=True, exist_ok=True)

    for viejo in raw_dir.glob("parte_*.txt"):
        viejo.unlink()

    for i, contenido in enumerate(partes, start=1):
        (raw_dir / f"parte_{i:03d}.txt").write_text(contenido + "\n", encoding="utf-8")

    meta = {
        "id": slug,
        "title": title,
        "author": author,
        "category": "General",
        "language": "es",
        "total_parts": len(partes),
    }
    if year:
        meta["year"] = year

    (raw_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    book_path.unlink()
    print(f"  Autor: {author} | {len(partes)} parte(s) creada(s) | Archivo original eliminado.")
    print(f"  Guarda las versiones editadas en: chunks_edited/{slug}/")


def main() -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    book_files = sorted(
        p for p in PDF_DIR.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if not book_files:
        print(f"No se encontraron archivos compatibles en {PDF_DIR}")
        return

    for book_path in book_files:
        procesar_libro(book_path)

    print(
        "\nListo. Cuando termines de editar las partes en chunks_edited/<slug>/, "
        "ejecuta: python3 scripts/merge_chunks.py"
    )


if __name__ == "__main__":
    main()
