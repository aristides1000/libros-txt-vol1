import json
import re
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from pypdf import PdfReader
except ImportError:
    raise SystemExit("Instala pypdf primero: pip install pypdf")

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "pdfs_raw"
CHUNKS_RAW_DIR = ROOT / "chunks_raw"
CHUNKS_EDITED_DIR = ROOT / "chunks_edited"

OBJETIVO = 10_000
MIN_CHARS = 8_000
MAX_CHARS = 12_000


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "libro"


def parse_pdf_filename(stem: str) -> tuple[str, str | None, str | None]:
    parts = [p.strip() for p in stem.split("--") if p.strip()]
    title = parts[0].replace("_", " ").strip() if parts else stem
    author = parts[1].replace("_", " ").strip() if len(parts) >= 2 else None
    year = parts[2].strip() if len(parts) >= 3 else None
    return title, author, year


def clean_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+", " ", text)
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


def detect_author(reader: PdfReader, title: str) -> str:
    meta = reader.metadata
    pdf_author = (getattr(meta, "author", None) or "").strip() if meta else ""
    if pdf_author and pdf_author.lower() not in {"unknown", "desconocido", "anonimo", "anónimo"}:
        return pdf_author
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


def procesar_pdf(pdf_path: Path) -> None:
    title, filename_author, year = parse_pdf_filename(pdf_path.stem)

    slug_parts = [slugify(title)]
    if filename_author:
        slug_parts.append(slugify(filename_author))
    if year:
        slug_parts.append(slugify(year))
    slug = "--".join(slug_parts)

    print(f"Convirtiendo y dividiendo: {pdf_path.name} -> chunks_raw/{slug}/")
    reader = PdfReader(str(pdf_path))
    pages_text = [page.extract_text() or "" for page in reader.pages]
    full_text = clean_text("\n\n".join(pages_text))

    if not full_text:
        print(
            f"  [OMITIDO] No se extrajo texto de {pdf_path.name} "
            "(puede ser un PDF escaneado). No se borró."
        )
        return

    author = filename_author if filename_author else detect_author(reader, title)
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

    pdf_path.unlink()
    print(f"  Autor: {author} | {len(partes)} parte(s) creada(s) | PDF original eliminado.")
    print(f"  Guarda las versiones editadas en: chunks_edited/{slug}/")


def main() -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    pdf_files = sorted(PDF_DIR.glob("*.pdf"))
    if not pdf_files:
        print(f"No se encontraron PDFs en {PDF_DIR}")
        return

    for pdf_path in pdf_files:
        procesar_pdf(pdf_path)

    print(
        "\nListo. Cuando termines de editar las partes en chunks_edited/<slug>/, "
        "ejecuta: python3 scripts/merge_chunks.py"
    )


if __name__ == "__main__":
    main()
