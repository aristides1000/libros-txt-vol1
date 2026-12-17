import json
import re
import unicodedata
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
    # Une palabras cortadas por guion al final de línea y limpia saltos excesivos
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", raw)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def main():
    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)

    pdf_files = sorted(PDF_DIR.glob("*.pdf"))
    if not pdf_files:
        print(f"No se encontraron PDFs en {PDF_DIR}")
        return

    catalog = []

    for pdf_path in pdf_files:
        title = pdf_path.stem.replace("_", " ").replace("-", " ").strip()
        slug = slugify(pdf_path.stem)
        txt_filename = f"{slug}.txt"
        txt_path = BOOKS_DIR / txt_filename

        print(f"Convirtiendo: {pdf_path.name} -> {txt_filename}")
        reader = PdfReader(str(pdf_path))
        pages_text = [page.extract_text() or "" for page in reader.pages]
        full_text = clean_text("\n\n".join(pages_text))

        txt_path.write_text(full_text, encoding="utf-8")

        catalog.append({
            "id": slug,
            "title": title,
            "author": "Por definir",
            "category": "General",
            "language": "es",
            "url": f"{BASE_URL}/books/{txt_filename}",
            "path": f"books/{txt_filename}",
            "words": len(full_text.split()),
            "chars": len(full_text),
            "size_kb": round(txt_path.stat().st_size / 1024, 1),
        })

    INDEX_PATH.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nListo: {len(catalog)} libro(s) procesados e índice guardado en {INDEX_PATH}")


if __name__ == "__main__":
    main()
