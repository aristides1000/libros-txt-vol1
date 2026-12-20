#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "$ROOT_DIR" || exit 1

# Detecta automáticamente .venv/bin/python, python3 o python
if [ -x "${ROOT_DIR}/.venv/bin/python" ]; then
  PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
else
  PYTHON_BIN="python"
fi

TARGET_SLUG="${1:-}"
MODEL="${2:-gemini-3.5-flash-lite}"
DELAY="${3:-12}"
RETRY_WAIT="${4:-60}"

# Configuración de idioma origen ('auto', 'es', 'en', etc.)
# Ejemplo: SOURCE_LANG=en scripts/run_clean_loop.sh
SOURCE_LANG="${SOURCE_LANG:-auto}"

# Configuración de OCR (puedes desactivarlo con: RUN_OCR=0 scripts/run_clean_loop.sh)
RUN_OCR="${RUN_OCR:-1}"
OCR_LANG="${OCR_LANG:-spa}"

PDF_DIR="pdfs_raw"
mkdir -p "$PDF_DIR" "chunks_raw" "chunks_edited"

# Paso 1: Aplicar OCR forzado a los PDFs en pdfs_raw/ y reemplazar el original
if [ "$RUN_OCR" = "1" ]; then
  mapfile -d '' PDF_FILES < <(find "$PDF_DIR" -maxdepth 1 -type f -iname '*.pdf' -print0 | sort -z)
  if [ "${#PDF_FILES[@]}" -gt 0 ]; then
    if ! command -v ocrmypdf >/dev/null 2>&1; then
      echo "[ERROR] No se encontró 'ocrmypdf'. Instálalo con: sudo apt install -y ocrmypdf tesseract-ocr tesseract-ocr-spa"
      exit 1
    fi

    echo "=== [1/5] Aplicando OCR forzado (${OCR_LANG}) a ${#PDF_FILES[@]} PDF(s) en ${PDF_DIR}/... ==="
    for pdf in "${PDF_FILES[@]}"; do
      tmp_pdf="${pdf}.ocr.tmp.pdf"
      echo "  -> OCR: $(basename "$pdf")"
      if ocrmypdf --force-ocr -l "$OCR_LANG" --clean --deskew "$pdf" "$tmp_pdf"; then
        mv -f "$tmp_pdf" "$pdf"
        echo "     [OK] Original reemplazado por la versión con OCR limpio."
      else
        rm -f "$tmp_pdf"
        echo "[ERROR] Falló ocrmypdf en: $(basename "$pdf"). Se conserva el original."
        exit 1
      fi
    done
  fi
fi

# Paso 2: Si hay libros compatibles en pdfs_raw/, extraerlos y dividirlos en chunks_raw/<slug>/
RAW_BOOK_COUNT=$(find "$PDF_DIR" -maxdepth 1 -type f \( \
  -iname '*.pdf' -o -iname '*.epub' -o -iname '*.txt' -o -iname '*.md' \
  -o -iname '*.html' -o -iname '*.htm' -o -iname '*.xhtml' \
  -o -iname '*.docx' -o -iname '*.fb2' -o -iname '*.rtf' \
  -o -iname '*.mobi' -o -iname '*.azw3' \
\) | wc -l)

if [ "$RAW_BOOK_COUNT" -gt 0 ]; then
  echo "=== [2/5] Detectado(s) ${RAW_BOOK_COUNT} libro(s) en ${PDF_DIR}/. Ejecutando convert_pdfs.py... ==="
  if ! "$PYTHON_BIN" scripts/convert_pdfs.py; then
    echo "[ERROR] Falló scripts/convert_pdfs.py."
    exit 1
  fi
fi

# Paso 3: Determinar qué slug(s) procesar
SLUGS=()
if [ -n "$TARGET_SLUG" ]; then
  if [ ! -d "chunks_raw/${TARGET_SLUG}" ]; then
    echo "[ERROR] No existe la carpeta: chunks_raw/${TARGET_SLUG}"
    exit 1
  fi
  SLUGS=("$TARGET_SLUG")
else
  while IFS= read -r dir; do
    [ -n "$dir" ] && SLUGS+=("$(basename "$dir")")
  done < <(find chunks_raw -mindepth 1 -maxdepth 1 -type d | sort)
fi

if [ "${#SLUGS[@]}" -eq 0 ]; then
  echo "[AVISO] No hay libros compatibles en ${PDF_DIR}/ ni libros pendientes en chunks_raw/."
  exit 0
fi

finalize_and_push() {
  local slug="$1"
  local raw_dir="chunks_raw/${slug}"
  local edited_dir="chunks_edited/${slug}"

  echo "[AUTO] Eliminando carpetas temporales de '${slug}'..."
  rm -rf "$raw_dir" "$edited_dir"

  echo ""
  echo "--- Subiendo cambios a GitHub ---"
  git status
  git add .

  if git diff --cached --quiet; then
    echo "[GIT] No hay cambios nuevos para confirmar."
  else
    git commit -m "feat: add ${slug} cleaned text"
    if git push; then
      echo "[COMPLETADO] '${slug}' unido en books/, temporales eliminados y subido a GitHub."
    else
      echo "[ERROR] Falló git push. El commit quedó guardado localmente; revisa tu conexión o credenciales."
      exit 1
    fi
  fi
}

process_slug() {
  local slug="$1"
  local raw_dir="chunks_raw/${slug}"
  local edited_dir="chunks_edited/${slug}"

  mkdir -p "$edited_dir"

  echo ""
  echo "=== [3/5] Iniciando limpieza IA para '${slug}' | modelo=${MODEL} | idioma=${SOURCE_LANG} | delay=${DELAY}s | reintento=${RETRY_WAIT}s ==="
  echo "Presiona Ctrl+C para detenerlo en cualquier momento."

  while true; do
    local raw_count edited_count edited_after
    raw_count=$(find "$raw_dir" -maxdepth 1 -type f -name 'parte_*.txt' | wc -l)
    edited_count=$(find "$edited_dir" -maxdepth 1 -type f -name 'parte_*.txt' | wc -l)

    if [ "$raw_count" -eq 0 ]; then
      echo "[ERROR] No hay archivos parte_*.txt en ${raw_dir}."
      return 1
    fi

    if [ "$edited_count" -ge "$raw_count" ]; then
      echo ""
      echo "[LISTO] Todas las partes están completadas (${edited_count}/${raw_count})."
      break
    fi

    echo ""
    echo "--- Progreso: ${edited_count}/${raw_count} partes editadas. Ejecutando limpieza... ---"
    "$PYTHON_BIN" scripts/clean_with_gemini_api.py "$slug" --model "$MODEL" --delay "$DELAY" --source-lang "$SOURCE_LANG"

    edited_after=$(find "$edited_dir" -maxdepth 1 -type f -name 'parte_*.txt' | wc -l)
    if [ "$edited_after" -ge "$raw_count" ]; then
      echo ""
      echo "[LISTO] Limpieza finalizada (${edited_after}/${raw_count})."
      break
    fi

    echo "[PAUSA] Aún faltan $((raw_count - edited_after)) partes. Esperando ${RETRY_WAIT}s para reintentar..."
    sleep "$RETRY_WAIT"
  done

  echo ""
  echo "=== [4/5] Verificando integridad local (sin API)... ==="
  if "$PYTHON_BIN" scripts/verify_chunks.py "$slug"; then
    echo ""
    echo "=== [5/5] Verificación OK. Uniendo libro y publicando... ==="
    if "$PYTHON_BIN" scripts/merge_chunks.py "$slug"; then
      finalize_and_push "$slug"
    else
      echo "[ERROR] Falló merge_chunks.py. Se conservan las carpetas temporales."
      return 1
    fi
  else
    local verify_exit=$?
    if [ "$verify_exit" -eq 2 ]; then
      echo "[ERROR] No se pudo completar la verificación. Revisa las rutas."
      return 2
    fi
    echo ""
    read -r -p "¿Deseas unir '${slug}' con merge_chunks.py, eliminar temporales y hacer git push de todas formas? [s/N]: " RESP
    case "$RESP" in
      [sS]|[sS][iI]|[sS][íÍ]|[yY]|[yY][eE][sS])
        if "$PYTHON_BIN" scripts/merge_chunks.py "$slug"; then
          finalize_and_push "$slug"
        else
          echo "[ERROR] Falló merge_chunks.py. Se conservan las carpetas temporales."
          return 1
        fi
        ;;
      *)
        echo "[DETENIDO] Se conservan '${raw_dir}' y '${edited_dir}' para que revises o reproceses las partes señaladas."
        return 0
        ;;
    esac
  fi
}

for slug in "${SLUGS[@]}"; do
  process_slug "$slug"
done
