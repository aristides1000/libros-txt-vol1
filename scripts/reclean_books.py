import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOKS_DIR = ROOT / "books"
INDEX_PATH = ROOT / "data" / "books_index.json"


def postprocess_cleaned_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n")

    # 1. Elimina bloques que inician con '*' hasta encontrar una línea en blanco
    cleaned_lines: list[str] = []
    in_asterisk_note = False
    for line in normalized.split("\n"):
        stripped = line.strip()
        if re.match(r"^\s*\*", line):
            in_asterisk_note = True
            continue
        if in_asterisk_note:
            if not stripped:
                in_asterisk_note = False
            continue
        cleaned_lines.append(line)

    joined = "\n".join(cleaned_lines)

    # 2. Quita asteriscos pegados al final de palabra antes de espacio y cualquier '*' restante
    joined = re.sub(r"(\w)\*+(?=\s)", r"\1", joined)
    joined = re.sub(r"\*+", "", joined)

    # 3. Elimina saltos de línea que no estén precedidos por cierre de oración/puntuación
    joined = re.sub(r"(?<![.!?:…»”'\"])\s*\n+\s*", " ", joined)

    # 4. Normaliza espacios múltiples y saltos de párrafo excesivos
    joined = re.sub(r"[ \t]{2,}", " ", joined)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def reclean_and_refresh(target_slug: str | None = None) -> int:
    if not BOOKS_DIR.is_dir():
        print(f"[ERROR] No existe la carpeta {BOOKS_DIR}")
        return 1

    if target_slug:
        txt_files = [BOOKS_DIR / f"{target_slug}.txt"]
        if not txt_files[0].is_file():
            print(f"[ERROR] No existe {txt_files[0]}")
            return 1
    else:
        txt_files = sorted(BOOKS_DIR.glob("*.txt"))

    if not txt_files:
        print(f"[AVISO] No hay archivos .txt en {BOOKS_DIR}")
        return 0

    catalog: list[dict] = []
    catalog_by_id: dict[str, dict] = {}
    if INDEX_PATH.is_file():
        loaded = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            catalog = loaded
            catalog_by_id = {
                item["id"]: item
                for item in catalog
                if isinstance(item, dict) and item.get("id")
            }

    updated_count = 0
    for txt_path in txt_files:
        slug = txt_path.stem
        original_text = txt_path.read_text(encoding="utf-8")
        cleaned_text = postprocess_cleaned_text(original_text)
        final_content = cleaned_text + "\n" if cleaned_text else ""
        txt_path.write_text(final_content, encoding="utf-8")

        words = len(cleaned_text.split())
        chars = len(cleaned_text)
        size_kb = round(txt_path.stat().st_size / 1024, 1)

        if slug in catalog_by_id:
            item = catalog_by_id[slug]
            item["words"] = words
            item["chars"] = chars
            item["size_kb"] = size_kb

        updated_count += 1
        print(f"[OK] {slug}: words={words}, chars={chars}, size_kb={size_kb}")

    if INDEX_PATH.is_file() and updated_count > 0:
        INDEX_PATH.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\nActualizado {INDEX_PATH} ({updated_count} libro(s)).")

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Aplica limpieza post-proceso a books/*.txt y actualiza words, chars y size_kb en data/books_index.json."
    )
    parser.add_argument(
        "slug",
        nargs="?",
        help="Slug opcional del libro (ej: la-culpa-es-de-la-vaca--jaime-lopera-gutierrez--2008). Si se omite, limpia todos en books/.",
    )
    args = parser.parse_args()
    raise SystemExit(reclean_and_refresh(args.slug))


if __name__ == "__main__":
    main()
