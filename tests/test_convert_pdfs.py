import py_compile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPT_PATH = ROOT_DIR / "scripts" / "convert_pdfs.py"
BOOKS_DIR = ROOT_DIR / "books"


def test_convert_pdfs_existe_y_compila():
    assert SCRIPT_PATH.exists(), f"No existe {SCRIPT_PATH}"
    py_compile.compile(str(SCRIPT_PATH), doraise=True)


def test_carpeta_books_contiene_archivos_txt():
    assert BOOKS_DIR.exists(), f"No existe {BOOKS_DIR}"
    txt_files = list(BOOKS_DIR.glob("*.txt"))
    assert len(txt_files) > 0, "La carpeta books/ no tiene archivos .txt"
