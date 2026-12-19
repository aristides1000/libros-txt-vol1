import argparse
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_RAW_DIR = ROOT / "chunks_raw"
CHUNKS_EDITED_DIR = ROOT / "chunks_edited"

PART_PATTERN = re.compile(r"^parte_(\d+).*\.txt$", re.IGNORECASE)
WORD_PATTERN = re.compile(r"[a-zA-Z0-9áéíóúüñÁÉÍÓÚÜÑ]+")


def get_part_map(folder: Path) -> dict[int, Path]:
    found: dict[int, Path] = {}
    if not folder.is_dir():
        return found
    for p in folder.iterdir():
        if not p.is_file():
            continue
        match = PART_PATTERN.match(p.name)
        if match:
            found[int(match.group(1))] = p
    return found


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_words(text: str) -> list[str]:
    return [w.lower() for w in WORD_PATTERN.findall(text)]


def best_window_similarity(needle: list[str], haystack: list[str]) -> float:
    if not needle or not haystack:
        return 0.0
    n_len = len(needle)
    if len(haystack) <= n_len:
        return difflib.SequenceMatcher(None, needle, haystack).ratio()

    best = 0.0
    step = max(1, n_len // 5)
    for start in range(0, len(haystack) - n_len + 1, step):
        score = difflib.SequenceMatcher(None, needle, haystack[start : start + n_len]).ratio()
        if score > best:
            best = score
            if best >= 0.9:
                break
    return best


def verify_book(
    slug: str,
    min_ratio: float = 0.90,
    max_ratio: float = 1.08,
    edge_words: int = 30,
    min_edge_sim: float = 0.45,
) -> int:
    raw_dir = CHUNKS_RAW_DIR / slug
    edited_dir = CHUNKS_EDITED_DIR / slug

    if not raw_dir.is_dir():
        print(f"[ERROR] No existe la carpeta: {raw_dir}")
        return 2
    if not edited_dir.is_dir():
        print(f"[ERROR] No existe la carpeta: {edited_dir}")
        return 2

    raw_map = get_part_map(raw_dir)
    edited_map = get_part_map(edited_dir)

    if not raw_map:
        print(f"[ERROR] No hay archivos parte_*.txt en {raw_dir}")
        return 2

    all_nums = sorted(set(raw_map) | set(edited_map))
    issues: list[tuple[str, list[str], str]] = []

    print(f"[VERIFICACIÓN] {slug}: revisando {len(all_nums)} parte(s)...")

    for num in all_nums:
        label = f"parte_{num:03d}.txt"
        raw_path = raw_map.get(num)
        edited_path = edited_map.get(num)

        if raw_path is None:
            issues.append((label, ["Existe en chunks_edited/ pero no en chunks_raw/."], ""))
            continue
        if edited_path is None:
            issues.append((label, ["Falta en chunks_edited/."], ""))
            continue

        raw_text = normalize_ws(raw_path.read_text(encoding="utf-8"))
        edited_text = normalize_ws(edited_path.read_text(encoding="utf-8"))

        reasons: list[str] = []
        preview = ""

        if not raw_text:
            continue
        if not edited_text:
            issues.append((label, ["El archivo editado está vacío."], ""))
            continue

        ratio = len(edited_text) / len(raw_text)
        if ratio < min_ratio:
            reasons.append(f"Longitud baja: conserva {ratio * 100:.1f}% del original (mínimo {min_ratio * 100:.0f}%).")
        elif ratio > max_ratio:
            reasons.append(f"Longitud alta: {ratio * 100:.1f}% del original (máximo {max_ratio * 100:.0f}%).")

        raw_words = extract_words(raw_text)
        edited_words = extract_words(edited_text)

        sample_n = min(edge_words, len(raw_words), len(edited_words))
        if sample_n >= 8:
            start_sim = best_window_similarity(edited_words[:sample_n], raw_words[: sample_n * 3])
            end_sim = best_window_similarity(edited_words[-sample_n:], raw_words[-(sample_n * 3) :])

            if start_sim < min_edge_sim:
                reasons.append(f"Inicio distinto (similitud {start_sim * 100:.0f}%, mínimo {min_edge_sim * 100:.0f}%).")
            if end_sim < min_edge_sim:
                reasons.append(f"Final distinto (similitud {end_sim * 100:.0f}%, mínimo {min_edge_sim * 100:.0f}%).")

        if reasons:
            preview = (
                f"    RAW inicio : {raw_text[:100]}...\n"
                f"    EDIT inicio: {edited_text[:100]}...\n"
                f"    RAW final  : ...{raw_text[-100:]}\n"
                f"    EDIT final : ...{edited_text[-100:]}"
            )
            issues.append((label, reasons, preview))

    if not issues:
        print(f"[OK] Las {len(all_nums)} partes pasaron todos los filtros sin discrepancias.")
        return 0

    print(f"\n[ALERTA] Se encontraron {len(issues)} parte(s) con discrepancias:")
    for label, reasons, preview in issues:
        print(f"  - {label}:")
        for r in reasons:
            print(f"      * {r}")
        if preview:
            print(preview)

    return 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verifica localmente chunks_raw/<slug>/ contra chunks_edited/<slug>/ sin usar la API."
    )
    parser.add_argument("slug", help="Slug del libro (ej: huasipungo--jorge-icaza).")
    parser.add_argument("--min-ratio", type=float, default=0.90, help="Proporción mínima de longitud (por defecto 0.90).")
    parser.add_argument("--max-ratio", type=float, default=1.08, help="Proporción máxima de longitud (por defecto 1.08).")
    parser.add_argument("--edge-words", type=int, default=30, help="Palabras a comparar al inicio y final.")
    parser.add_argument("--min-edge-sim", type=float, default=0.45, help="Similitud mínima en inicio/final (0.0 a 1.0).")
    args = parser.parse_args()

    sys.exit(
        verify_book(
            slug=args.slug,
            min_ratio=args.min_ratio,
            max_ratio=args.max_ratio,
            edge_words=args.edge_words,
            min_edge_sim=args.min_edge_sim,
        )
    )


if __name__ == "__main__":
    main()
