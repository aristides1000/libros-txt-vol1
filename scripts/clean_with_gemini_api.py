import argparse
import os
import re
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_RAW_DIR = ROOT / "chunks_raw"
CHUNKS_EDITED_DIR = ROOT / "chunks_edited"
ENV_PATH = ROOT / ".env"

PART_PATTERN = re.compile(r"^parte_(\d+).*\.txt$", re.IGNORECASE)

SYSTEM_INSTRUCTION = """Actúa como un editor experto en limpieza y corrección de textos extraídos de PDF/OCR para lectura en voz alta (text-to-speech). Procesa el texto aplicando exactamente estos pasos:

1. Saltos de línea y fluidez: Une las líneas que se cortaron a mitad de una oración o palabra para que cada párrafo quede continuo y natural. Conserva los saltos de párrafo solo cuando realmente termina una idea.
2. Errores de OCR y ortografía: Corrige letras faltantes o cambiadas (por ejemplo, tildes omitidas, "i" o "l" confundidas, "rn" por "m", "0" por "o"), palabras mal unidas o mal separadas y signos de puntuación.
3. Ruido y caracteres sin sentido: Elimina letras sueltas, símbolos extraños de escaneo o ePub (como "<<"), números de página aislados y encabezados repetitivos que rompan la lectura.
4. Pies de página y notas: NO elimines las notas ni la sección de "Notas". Limpia en ellas los saltos de línea rotos, errores de OCR y marcas de ePub (como "<<").
5. Sentido de las oraciones: Asegúrate de que las oraciones sean coherentes y legibles dentro del contexto del libro, reparando únicamente los cortes o errores causados por el escaneo.

Reglas estrictas:
- No resumas, no omitas párrafos del cuerpo principal ni notas, y no inventes ideas ni contenido nuevo.
- No cambies el estilo, los modismos, dialectos ni grafías intencionales del autor; corrige solo fallos de escaneo o transcripción.
- Devuelve ÚNICAMENTE el texto corregido, sin saludos, explicaciones, comentarios ni bloques de código markdown."""


def get_part_files(raw_dir: Path) -> list[tuple[int, Path]]:
    found: list[tuple[int, Path]] = []
    for p in raw_dir.iterdir():
        if not p.is_file():
            continue
        match = PART_PATTERN.match(p.name)
        if match:
            found.append((int(match.group(1)), p))
    return sorted(found, key=lambda item: item[0])


def clean_chunk(
    client: genai.Client,
    model: str,
    raw_text: str,
    max_retries: int = 3,
    base_backoff: float = 20.0,
) -> str:
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        temperature=0.0,
    )

    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=raw_text,
                config=config,
            )
            if response.candidates:
                reason = str(response.candidates[0].finish_reason)
                if "MAX_TOKENS" in reason or "LENGTH" in reason:
                    raise RuntimeError(f"La respuesta se truncó por límite de tokens ({reason}).")
            cleaned = (response.text or "").strip()
            if not cleaned:
                raise RuntimeError("La API devolvió una respuesta vacía.")
            return cleaned
        except errors.APIError as exc:
            msg = str(exc)
            is_rate_limit = getattr(exc, "code", None) == 429 or "429" in msg or "RESOURCE_EXHAUSTED" in msg
            if is_rate_limit:
                if "PerDay" in msg or "per day" in msg.lower():
                    raise RuntimeError(
                        "Se alcanzó la cuota diaria (RPD) del plan gratuito para este modelo. "
                        "Vuelve a ejecutar el script mañana después del reinicio de cuota para retomar."
                    ) from exc
                if attempt < max_retries:
                    wait = base_backoff * attempt
                    print(f"     [429] Límite por minuto alcanzado. Reintentando en {wait:.0f}s ({attempt}/{max_retries})...")
                    time.sleep(wait)
                    continue
            raise
    raise RuntimeError("No se pudo procesar el fragmento tras varios reintentos.")


def process_book(
    client: genai.Client,
    slug: str,
    model: str,
    delay: float,
    force: bool = False,
) -> None:
    raw_dir = CHUNKS_RAW_DIR / slug
    if not raw_dir.is_dir():
        print(f"[OMITIDO] No existe la carpeta {raw_dir}")
        return

    parts = get_part_files(raw_dir)
    if not parts:
        print(f"[OMITIDO] No hay archivos parte_*.txt en {raw_dir}")
        return

    edited_dir = CHUNKS_EDITED_DIR / slug
    edited_dir.mkdir(parents=True, exist_ok=True)

    pending = [
        (num, path, edited_dir / f"parte_{num:03d}.txt")
        for num, path in parts
        if force or not (edited_dir / f"parte_{num:03d}.txt").is_file()
    ]

    if not pending:
        print(f"[AL DÍA] {slug}: todas las {len(parts)} partes ya están en chunks_edited/{slug}/")
        return

    print(f"[INICIO] {slug}: {len(pending)} pendiente(s) de {len(parts)} totales | modelo={model} | pausa={delay}s")

    for idx, (num, raw_path, out_path) in enumerate(pending, start=1):
        raw_text = raw_path.read_text(encoding="utf-8").strip()
        if not raw_text:
            print(f"  [{idx}/{len(pending)}] {raw_path.name} está vacío, se omite.")
            continue

        print(f"  [{idx}/{len(pending)}] Procesando {raw_path.name} -> {out_path.name} ...", end=" ", flush=True)
        try:
            cleaned = clean_chunk(client, model, raw_text)
        except RuntimeError as exc:
            print(f"\n[DETENIDO] {exc}")
            print("           El progreso anterior ya quedó guardado.")
            return
        except Exception as exc:
            print(f"\n[ERROR] Falló {raw_path.name}: {exc}")
            print("        Puedes volver a ejecutar el script más tarde para retomar.")
            return

        out_path.write_text(cleaned + "\n", encoding="utf-8")
        print(f"OK ({len(cleaned)} chars)")

        if idx < len(pending) and delay > 0:
            time.sleep(delay)

    print(f"[COMPLETADO] {slug}: proceso finalizado. Ahora puedes ejecutar: python scripts/merge_chunks.py {slug}")


def main() -> None:
    load_dotenv(dotenv_path=ENV_PATH)

    parser = argparse.ArgumentParser(
        description="Limpia fragmentos OCR en chunks_raw/<slug>/ usando la API de Gemini y los guarda en chunks_edited/<slug>/."
    )
    parser.add_argument(
        "slug",
        nargs="?",
        help="Slug específico del libro (ej: huasipungo--jorge-icaza). Si se omite, procesa todas las carpetas en chunks_raw/.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        help="Modelo de Gemini a usar (por defecto lee GEMINI_MODEL del .env o usa gemini-3.5-flash-lite).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=float(os.getenv("GEMINI_DELAY_SECONDS", "6")),
        help="Pausa en segundos entre peticiones para respetar el límite por minuto.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reprocesa y sobrescribe archivos que ya existan en chunks_edited/<slug>/.",
    )
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "pega_aqui_tu_api_key_real":
        print(f"[ERROR] Configura una GEMINI_API_KEY válida en {ENV_PATH}")
        sys.exit(1)

    if args.slug:
        slugs = [args.slug]
    else:
        if not CHUNKS_RAW_DIR.is_dir():
            print(f"[ERROR] No existe la carpeta {CHUNKS_RAW_DIR}")
            sys.exit(1)
        slugs = sorted(p.name for p in CHUNKS_RAW_DIR.iterdir() if p.is_dir())

    if not slugs:
        print(f"No hay carpetas de libros en {CHUNKS_RAW_DIR}")
        return

    client = genai.Client(api_key=api_key)
    for slug in slugs:
        process_book(client, slug, model=args.model, delay=args.delay, force=args.force)


if __name__ == "__main__":
    main()
