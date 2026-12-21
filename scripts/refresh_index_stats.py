import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOKS_DIR = ROOT / "books"
INDEX_PATH = ROOT / "data" / "books_index.json"


def refresh_stats(target_slug: str | None = None) -> int:
    if not INDEX_PATH.is_file():
        print(f"[ERROR] No existe {INDEX_PATH}")
        return 1

    catalog = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    if not isinstance(catalog, list):
        print("[ERROR] data/books_index.json no tiene una lista válida.")
        return 1

    updated = 0
    for item in catalog:
        if not isinstance(item, dict):
            continue
        slug = item.get("id") or ""
        if target_slug and slug != target_slug:
            continue

        rel_path = item.get("path") or f"books/{slug}.txt"
        txt_path = ROOT / rel_path
        if not txt_path.is_file():
            print(f"[AVISO] No se encontró {txt_path} para '{slug}', se omite.")
            continue

        # Normaliza saltos de línea igual que merge_chunks.py al unir partes
        full_text = txt_path.read_text(encoding="utf-8").strip()
        item["words"] = len(full_text.split())
        item["chars"] = len(full_text)
        item["size_kb"] = round(txt_path.stat().st_size / 1024, 1)
        updated += 1
        print(
            f"[OK] {slug}: words={item['words']}, chars={item['chars']}, size_kb={item['size_kb']}"
        )

    if updated > 0:
        INDEX_PATH.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\nActualizado {INDEX_PATH} ({updated} libro(s)).")
    else:
        print("\nNo se actualizó ningún libro.")

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Recalcula words, chars y size_kb en data/books_index.json desde books/*.txt."
    )
    parser.add_argument("slug", nargs="?", help="Slug opcional del libro a actualizar.")
    args = parser.parse_args()
    raise SystemExit(refresh_stats(args.slug))


if __name__ == "__main__":
    main()
