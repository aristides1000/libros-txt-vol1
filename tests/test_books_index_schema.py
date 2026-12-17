import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
INDEX_PATH = ROOT_DIR / "data" / "books_index.json"
BOOKS_DIR = ROOT_DIR / "books"


def _iter_entries(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if "books" in data and isinstance(data["books"], list):
            return data["books"]
        return list(data.values())
    raise AssertionError(f"Formato inesperado en books_index.json: {type(data).__name__}")


def test_books_index_es_json_valido():
    assert INDEX_PATH.exists(), f"No existe {INDEX_PATH}"
    content = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    entries = _iter_entries(content)
    assert isinstance(entries, list)
    assert len(entries) > 0, "books_index.json no contiene libros"


def test_entradas_tienen_metadatos_y_txt_existe():
    content = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    entries = _iter_entries(content)

    for entry in entries:
        assert isinstance(entry, dict), f"Entrada inválida: {entry!r}"
        assert entry.get("title") or entry.get("id"), f"Falta title/id en: {entry}"

        ref = entry.get("file") or entry.get("path") or entry.get("url")
        assert ref, f"Falta referencia file/path/url en: {entry}"

        if isinstance(ref, str) and not ref.startswith(("http://", "https://")):
            rel = Path(ref)
            candidate = ROOT_DIR / rel if rel.parts[0] == "books" else BOOKS_DIR / rel
            assert candidate.exists(), f"No se encontró el archivo .txt: {candidate}"
