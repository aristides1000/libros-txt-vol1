import argparse
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_RAW_DIR = ROOT / "chunks_raw"
CHUNKS_EDITED_DIR = ROOT / "chunks_edited"
BOOKS_DIR = ROOT / "books"
INDEX_PATH = ROOT / "data" / "books_index.json"

BASE_URL = "https://aristides1000.github.io/libros-txt-vol1"
PART_PATTERN = re.compile(r"^parte_(\d+).*\.txt$", re.IGNORECASE)


def load_existing_catalog() -> dict[str, dict]:
    if not INDEX_PATH.exists():
        return {}
    try:
        items = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        return {item["id"]: item for item in items if isinstance(item, dict) and "id" in item}
    except Exception:
        return {}


def parse_slug_fallback(slug: str) -> dict:
    parts = [p.strip() for p in slug.split("--") if p.strip()]
    title = parts[0].replace("-", " ").title() if parts else slug
    author = parts[1].replace("-", " ").title() if len(parts) >= 2 else "Desconocido"
    meta = {
        "id": slug,
        "title": title,
        "author": author,
        "category": "General",
        "language": "es",
    }
    if len(parts) >= 3:
        meta["year"] = parts[2]
    return meta


def load_meta(slug: str) -> dict:
    meta_path = CHUNKS_RAW_DIR / slug / "meta.json"
    if meta_path.is_file():
        return json.loads(meta_path.read_text(encoding="utf-8"))
    return parse_slug_fallback(slug)


def normalize_part_files(slug: str, edited_dir: Path) -> list[Path] | None:
    grouped: dict[int, list[Path]] = {}
    for p in edited_dir.iterdir():
        if not p.is_file():
            continue
        match = PART_PATTERN.match(p.name)
        if not match:
            continue
        part_num = int(match.group(1))
        grouped.setdefault(part_num, []).append(p)

    if not grouped:
        return []

    duplicates = {num: sorted(paths, key=lambda x: x.name) for num, paths in grouped.items() if len(paths) > 1}
    if duplicates:
        print(f"[ERROR] {slug}: hay archivos duplicados para la misma parte:")
        for num, paths in sorted(duplicates.items()):
            names = ", ".join(p.name for p in paths)
            print(f"        Parte {num:03d}: {names}")
        print("        Deja solo un archivo por número de parte y vuelve a ejecutar el script.")
        return None

    normalized: list[Path] = []
    for part_num in sorted(grouped):
        current_path = grouped[part_num][0]
        target_name = f"parte_{part_num:03d}.txt"
        target_path = edited_dir / target_name
        if current_path.name != target_name:
            current_path.rename(target_path)
            print(f"[RENOMBRADO] {slug}: {current_path.name} -> {target_name}")
        normalized.append(target_path)

    return normalized


def merge_book(slug: str, catalog_by_id: dict[str, dict], clean: bool = False) -> bool:
    edited_dir = CHUNKS_EDITED_DIR / slug
    if not edited_dir.is_dir():
        print(f"[OMITIDO] No existe la carpeta {edited_dir}")
        return False

    part_files = normalize_part_files(slug, edited_dir)
    if part_files is None:
        return False
    if not part_files:
        print(f"[OMITIDO] No hay archivos parte_*.txt en {edited_dir}")
        return False

    meta = load_meta(slug)
    expected = meta.get("total_parts")
    if isinstance(expected, int) and len(part_files) < expected:
        print(
            f"[AVISO] {slug}: se encontraron {len(part_files)} de {expected} partes esperadas. "
            "Se omite hasta que estén todas."
        )
        return False

    contents = [p.read_text(encoding="utf-8").strip() for p in part_files]
    full_text = "\n\n".join(c for c in contents if c)

    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    txt_filename = f"{slug}.txt"
    txt_path = BOOKS_DIR / txt_filename
    txt_path.write_text(full_text + "\n", encoding="utf-8")

    entry = {
        "id": slug,
        "title": meta.get("title", slug),
        "author": meta.get("author", "Desconocido"),
        "category": meta.get("category", "General"),
        "language": meta.get("language", "es"),
        "url": f"{BASE_URL}/books/{txt_filename}",
        "path": f"books/{txt_filename}",
        "words": len(full_text.split()),
        "chars": len(full_text),
        "size_kb": round(txt_path.stat().st_size / 1024, 1),
    }
    if meta.get("year"):
        entry["year"] = meta["year"]

    catalog_by_id[slug] = entry
    print(f"[OK] Unificado: books/{txt_filename} ({len(part_files)} partes, {entry['words']} palabras)")

    if clean:
        shutil.rmtree(edited_dir, ignore_errors=True)
        raw_dir = CHUNKS_RAW_DIR / slug
        if raw_dir.is_dir():
            shutil.rmtree(raw_dir, ignore_errors=True)
        print(f"     Carpetas temporales de '{slug}' eliminadas.")

    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Unifica partes editadas desde chunks_edited/<slug>/ hacia books/<slug>.txt."
    )
    parser.add_argument(
        "slug",
        nargs="?",
        help="Slug específico del libro (ej: huasipungo--jorge-icaza). Si se omite, procesa todos.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Elimina chunks_raw/<slug>/ y chunks_edited/<slug>/ tras unificar correctamente.",
    )
    args = parser.parse_args()

    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    CHUNKS_EDITED_DIR.mkdir(parents=True, exist_ok=True)

    if args.slug:
        slugs = [args.slug]
    else:
        slugs = sorted(p.name for p in CHUNKS_EDITED_DIR.iterdir() if p.is_dir())

    if not slugs:
        print(f"No hay carpetas de libros en {CHUNKS_EDITED_DIR}")
        return

    catalog_by_id = load_existing_catalog()
    merged = sum(merge_book(slug, catalog_by_id, clean=args.clean) for slug in slugs)

    if merged > 0:
        catalog = sorted(catalog_by_id.values(), key=lambda x: x["title"].lower())
        INDEX_PATH.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nCatálogo actualizado: {merged} libro(s) unificado(s). Total: {len(catalog)}")
    else:
        print("\nNo se unificó ningún libro.")


if __name__ == "__main__":
    main()
