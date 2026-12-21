import argparse
import os
import re
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

try:
    from langdetect import DetectorFactory, LangDetectException, detect_langs
    DetectorFactory.seed = 0
    HAS_LANGDETECT = True
except ImportError:
    HAS_LANGDETECT = False

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_RAW_DIR = ROOT / "chunks_raw"
CHUNKS_EDITED_DIR = ROOT / "chunks_edited"
ENV_PATH = ROOT / ".env"

PART_PATTERN = re.compile(r"^parte_(\d+).*\.txt$", re.IGNORECASE)
LANG_META_FILENAME = ".source_lang"

LANG_NAMES_ES = {
    "en": "inglés",
    "fr": "francés",
    "pt": "portugués",
    "it": "italiano",
    "de": "alemán",
    "ca": "catalán",
    "gl": "gallego",
    "nl": "neerlandés",
    "ru": "ruso",
    "ja": "japonés",
    "zh-cn": "chino",
    "zh-tw": "chino",
    "ko": "coreano",
    "ar": "árabe",
    "pl": "polaco",
    "ro": "rumano",
    "sv": "sueco",
}

SYSTEM_INSTRUCTION = """Actúa como un editor experto en limpieza y corrección de textos extraídos de PDF/OCR para lectura en voz alta (text-to-speech). Procesa el texto aplicando exactamente estos pasos:

1. Saltos de línea sin punto: Elimina cualquier salto de línea que NO esté precedido por un punto (`.`, `…`, `."`, `.”`, `.»`, etc.) y reemplázalo por un solo espacio (` `) para que las palabras nunca queden pegadas. Conserva los saltos de párrafo únicamente cuando la frase anterior termine con punto y cierre una idea completa.
2. Eliminación total de notas y asteriscos: Elimina por completo todas las notas al pie, notas al margen, llamadas de nota y cualquier nota o aclaración que comience con asterisco (`*`) o contenga asteriscos (`*`) de nota. No dejes notas sueltas ni bloques de notas al final.
3. Errores de OCR y ortografía: Corrige letras faltantes o cambiadas (por ejemplo, tildes omitidas, "i" o "l" confundidas, "rn" por "m", "0" por "o"), palabras mal unidas o mal separadas y signos de puntuación.
4. Ruido y caracteres sin sentido: Elimina letras sueltas, símbolos extraños de escaneo o ePub (como "<<"), números de página aislados y encabezados repetitivos que rompan la lectura.
5. Sentido de las oraciones: Asegúrate de que las oraciones sean coherentes y legibles dentro del contexto del libro, reparando únicamente los cortes o errores causados por el escaneo.

Reglas estrictas:
- No resumas ni omitas párrafos del cuerpo principal ni contenido narrativo real, salvo las notas y elementos con asterisco pedidos.
- No cambies el estilo, los modismos, dialectos ni grafías intencionales del autor; corrige solo fallos de escaneo o transcripción.
- Devuelve ÚNICAMENTE el texto corregido, sin saludos, explicaciones, comentarios ni bloques de código markdown."""


def build_system_instruction(source_lang: str) -> str:
    lang = (source_lang or "es").strip().lower()
    if lang.startswith("es"):
        return SYSTEM_INSTRUCTION

    lang_label = LANG_NAMES_ES.get(lang, f"idioma ({lang})")
    return f"""Actúa como un traductor literario y editor experto en limpieza de textos extraídos de PDF/OCR para lectura en voz alta (text-to-speech). El texto original está en {lang_label}. Procesa el fragmento aplicando exactamente estos pasos:

1. Saltos de línea sin punto: Elimina cualquier salto de línea que NO esté precedido por un punto (`.`, `…`, `."`, `.”`, `.»`, etc.) y reemplázalo por un solo espacio (` `) para que las palabras nunca queden pegadas. Conserva los saltos de párrafo solo cuando realmente termina una oración con punto y cierra una idea.
2. Eliminación total de notas y asteriscos: Elimina por completo todas las notas, notas al pie y cualquier línea o bloque que comience con asterisco (`*`) o tenga asteriscos (`*`) de nota.
3. Limpieza de OCR: Corrige errores evidentes de escaneo o ePub (letras confundidas, palabras pegadas o partidas, ruido visual, símbolos como "<<", números de página aislados y encabezados repetitivos).
4. Traducción fiel al español neutro: Traduce todo el contenido del {lang_label} al español natural, claro y fluido, pensado para escucharse en voz alta. Mantén consistencia en nombres propios, lugares, títulos y términos técnicos o históricos.
5. Coherencia narrativa: Asegura que la sintaxis, puntuación y signos de interrogación/exclamación (¿?, ¡!) sean correctos en español.

Reglas estrictas:
- No resumas ni omitas el contenido principal, salvo las notas y elementos con asterisco pedidos.
- Si alguna frase o término ya está en español o es un nombre propio, consérvalo con naturalidad.
- Devuelve ÚNICAMENTE el texto traducido y corregido al español, sin saludos, explicaciones, comentarios ni bloques de código markdown."""


def get_part_files(raw_dir: Path) -> list[tuple[int, Path]]:
    found: list[tuple[int, Path]] = []
    for p in raw_dir.iterdir():
        if not p.is_file():
            continue
        match = PART_PATTERN.match(p.name)
        if match:
            found.append((int(match.group(1)), p))
    return sorted(found, key=lambda item: item[0])


def detect_book_language(parts: list[tuple[int, Path]], sample_chars: int = 4500) -> str:
    """Detecta el idioma principal del libro tomando muestras de inicio, mitad y final."""
    if not HAS_LANGDETECT:
        print("[AVISO] 'langdetect' no está instalado. Se asumirá español ('es').")
        print("        Instálalo con: pip install langdetect")
        return "es"

    if not parts:
        return "es"

    indices = sorted({0, len(parts) // 2, len(parts) - 1})
    per_part = max(500, sample_chars // len(indices))
    chunks: list[str] = []

    for idx in indices:
        _, path = parts[idx]
        text = path.read_text(encoding="utf-8", errors="ignore").strip()
        if not text:
            continue
        if len(text) > per_part:
            start = max(0, (len(text) - per_part) // 2)
            chunks.append(text[start : start + per_part])
        else:
            chunks.append(text)

    combined = "\n\n".join(chunks).strip()
    if len(combined) < 40:
        return "es"

    try:
        candidates = detect_langs(combined)
        if candidates:
            top = candidates[0]
            lang = top.lang.lower()
            print(f"[IDIOMA] Detectado localmente: '{lang}' (confianza {top.prob * 100:.1f}%)")
            return lang
    except LangDetectException:
        pass

    print("[AVISO] No se pudo determinar el idioma con certeza; se usará 'es'.")
    return "es"


def resolve_source_lang(parts: list[tuple[int, Path]], requested: str, edited_dir: Path) -> str:
    req = (requested or "auto").strip().lower()
    if req != "auto":
        print(f"[IDIOMA] Idioma origen forzado manualmente: '{req}'")
        return req

    meta_path = edited_dir / LANG_META_FILENAME
    if meta_path.is_file():
        saved = meta_path.read_text(encoding="utf-8").strip().lower()
        if saved:
            print(f"[IDIOMA] Reutilizando idioma guardado en {meta_path.name}: '{saved}'")
            return saved

    return detect_book_language(parts)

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

    # 2. Si un asterisco va pegado a una palabra antes de espacio (ej. "texto* palabra"), conserva espacio limpio
    joined = re.sub(r"(\w)\*+(?=\s)", r"\1", joined)
    # Elimina cualquier otro asterisco restante
    joined = re.sub(r"\*+", "", joined)

    # 3. Une saltos de línea que no cierran oración con punto/signo final
    joined = re.sub(r"(?<![.!?:…»”'\"])\s*\n+\s*", " ", joined)

    # 4. Limpia espacios duplicados y saltos de línea excesivos
    joined = re.sub(r"[ \t]{2,}", " ", joined)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()

def clean_chunk(
    client: genai.Client,
    model: str,
    raw_text: str,
    system_instruction: str,
    max_retries: int = 3,
    base_backoff: float = 20.0,
) -> str:
    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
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
            cleaned = postprocess_cleaned_text(cleaned)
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
    source_lang: str = "auto",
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

    detected_lang = resolve_source_lang(parts, source_lang, edited_dir)
    (edited_dir / LANG_META_FILENAME).write_text(detected_lang + "\n", encoding="utf-8")
    is_translation = not detected_lang.startswith("es")
    system_instruction = build_system_instruction(detected_lang)

    pending = [
        (num, path, edited_dir / f"parte_{num:03d}.txt")
        for num, path in parts
        if force or not (edited_dir / f"parte_{num:03d}.txt").is_file()
    ]

    if not pending:
        print(f"[AL DÍA] {slug}: todas las {len(parts)} partes ya están en chunks_edited/{slug}/")
        return

    mode_label = f"traducción {detected_lang} -> es + limpieza" if is_translation else "limpieza OCR (es)"
    print(f"[INICIO] {slug}: {len(pending)} pendiente(s) de {len(parts)} totales | modo={mode_label} | modelo={model} | pausa={delay}s")

    for idx, (num, raw_path, out_path) in enumerate(pending, start=1):
        raw_text = raw_path.read_text(encoding="utf-8").strip()
        if not raw_text:
            print(f"  [{idx}/{len(pending)}] {raw_path.name} está vacío, se omite.")
            continue

        print(f"  [{idx}/{len(pending)}] Procesando {raw_path.name} -> {out_path.name} ...", end=" ", flush=True)
        try:
            cleaned = clean_chunk(client, model, raw_text, system_instruction=system_instruction)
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
        description="Limpia (y traduce al español si es otro idioma) fragmentos OCR en chunks_raw/<slug>/ usando Gemini."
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
        "--source-lang",
        default=os.getenv("SOURCE_LANG", "auto"),
        help="Idioma origen ('auto' para detección local con langdetect, o código como 'es', 'en', 'fr', 'pt').",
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
        process_book(
            client,
            slug,
            model=args.model,
            delay=args.delay,
            force=args.force,
            source_lang=args.source_lang,
        )


if __name__ == "__main__":
    main()
