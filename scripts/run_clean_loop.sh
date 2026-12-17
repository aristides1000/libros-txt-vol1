#!/usr/bin/env bash
set -u

SLUG="${1:-huasipungo--jorge-icaza}"
MODEL="${2:-gemini-3.5-flash-lite}"
DELAY="${3:-12}"
RETRY_WAIT="${4:-60}"

RAW_DIR="chunks_raw/${SLUG}"
EDITED_DIR="chunks_edited/${SLUG}"

if [ ! -d "$RAW_DIR" ]; then
  echo "[ERROR] No existe la carpeta: $RAW_DIR"
  exit 1
fi

mkdir -p "$EDITED_DIR"

echo "Iniciando flujo automático para '$SLUG' | modelo=$MODEL | delay=${DELAY}s | reintento=${RETRY_WAIT}s"
echo "Presiona Ctrl+C para detenerlo en cualquier momento."

while true; do
  RAW_COUNT=$(find "$RAW_DIR" -maxdepth 1 -type f -name 'parte_*.txt' | wc -l)
  EDITED_COUNT=$(find "$EDITED_DIR" -maxdepth 1 -type f -name 'parte_*.txt' | wc -l)

  if [ "$EDITED_COUNT" -ge "$RAW_COUNT" ] && [ "$RAW_COUNT" -gt 0 ]; then
    echo ""
    echo "[LISTO] Todas las partes están completadas (${EDITED_COUNT}/${RAW_COUNT})."
    break
  fi

  echo ""
  echo "--- Progreso: ${EDITED_COUNT}/${RAW_COUNT} partes editadas. Ejecutando limpieza... ---"
  python scripts/clean_with_gemini_api.py "$SLUG" --model "$MODEL" --delay "$DELAY"

  EDITED_AFTER=$(find "$EDITED_DIR" -maxdepth 1 -type f -name 'parte_*.txt' | wc -l)
  if [ "$EDITED_AFTER" -ge "$RAW_COUNT" ]; then
    echo ""
    echo "[LISTO] Limpieza finalizada (${EDITED_AFTER}/${RAW_COUNT})."
    break
  fi

  echo "[PAUSA] Aún faltan $((RAW_COUNT - EDITED_AFTER)) partes. Esperando ${RETRY_WAIT}s para reintentar..."
  sleep "$RETRY_WAIT"
done

finalize_and_push() {
  echo "[AUTO] Eliminando carpetas temporales..."
  rm -rf "$RAW_DIR" "$EDITED_DIR"

  echo ""
  echo "--- Subiendo cambios a GitHub ---"
  git status
  git add .

  if git diff --cached --quiet; then
    echo "[GIT] No hay cambios nuevos para confirmar."
  else
    git commit -m "feat: add ${SLUG} cleaned text"
    if git push; then
      echo "[COMPLETADO] '$SLUG' unido en books/, carpetas temporales eliminadas y subido a GitHub."
    else
      echo "[ERROR] Falló git push. El commit quedó guardado localmente; revisa tu conexión o credenciales."
      exit 1
    fi
  fi
}

echo ""
echo "--- Verificando integridad local (sin API)... ---"
if python scripts/verify_chunks.py "$SLUG"; then
  echo ""
  echo "[AUTO] Todas las partes pasaron la verificación. Uniendo libro..."
  if python scripts/merge_chunks.py "$SLUG"; then
    finalize_and_push
  else
    echo "[ERROR] Falló merge_chunks.py. Se conservan las carpetas temporales."
    exit 1
  fi
else
  VERIFY_EXIT=$?
  if [ "$VERIFY_EXIT" -eq 2 ]; then
    echo "[ERROR] No se pudo completar la verificación. Revisa las rutas."
    exit 2
  fi
  echo ""
  read -r -p "¿Deseas unir con merge_chunks.py, eliminar temporales y hacer git push de todas formas? [s/N]: " RESP
  case "$RESP" in
    [sS]|[sS][iI]|[sS][íÍ]|[yY]|[yY][eE][sS])
      if python scripts/merge_chunks.py "$SLUG"; then
        finalize_and_push
      else
        echo "[ERROR] Falló merge_chunks.py. Se conservan las carpetas temporales."
        exit 1
      fi
      ;;
    *)
      echo "[DETENIDO] Se conservan '$RAW_DIR' y '$EDITED_DIR' para que revises o reproceses las partes señaladas."
      exit 0
      ;;
  esac
fi
