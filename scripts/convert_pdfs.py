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
BOOKS_DIR = ROOT / "books"
INDEX_PATH = ROOT / "data" / "books_index.json"

BASE_URL = "https://aristides1000.github.io/libros-txt-vol1"


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "libro"


def clean_text(raw: str) -> str:
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", raw)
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


def load_existing_catalog() -> dict:
    if not INDEX_PATH.exists():
        return {}
    try:
        items = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        return {item["id"]: item for item in items if isinstance(item, dict) and "id" in item}
    except Exception:
        return {}


def main():
    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)

    pdf_files = sorted(PDF_DIR.glob("*.pdf"))
    if not pdf_files:
        print(f"No se encontraron PDFs en {PDF_DIR}")
        return

    catalog_by_id = load_existing_catalog()
    processed = 0

    for pdf_path in pdf_files:
        title = pdf_path.stem.replace("_", " ").replace("-", " ").strip()
        slug = slugify(pdf_path.stem)
        txt_filename = f"{slug}.txt"
        txt_path = BOOKS_DIR / txt_filename

        print(f"Convirtiendo: {pdf_path.name} -> {txt_filename}")
        reader = PdfReader(str(pdf_path))
        pages_text = [page.extract_text() or "" for page in reader.pages]
        full_text = clean_text("\n\n".join(pages_text))

        if not full_text:
            print(
                f"  [OMITIDO] No se extrajo texto de {pdf_path.name} "
                "(puede ser un PDF escaneado). No se borró."
            )
            continue

        txt_path.write_text(full_text, encoding="utf-8")
        author = detect_author(reader, title)

        catalog_by_id[slug] = {
            "id": slug,
            "title": title,
            "author": author,
            "category": "General",
            "language": "es",
            "url": f"{BASE_URL}/books/{txt_filename}",
            "path": f"books/{txt_filename}",
            "words": len(full_text.split()),
            "chars": len(full_text),
            "size_kb": round(txt_path.stat().st_size / 1024, 1),
        }

        pdf_path.unlink()
        processed += 1
        print(f"  Autor detectado: {author} | PDF original eliminado.")

    catalog = sorted(catalog_by_id.values(), key=lambda x: x["title"].lower())
    INDEX_PATH.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nListo: {processed} libro(s) nuevo(s) procesados. Total en catálogo: {len(catalog)}")


if __name__ == "__main__":
    main()
