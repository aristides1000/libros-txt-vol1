# libros-txt-vol1

Repositorio estático (CDN en GitHub Pages) de libros convertidos a texto plano (`.txt`) y catálogo JSON consumido por la aplicación **Texto a Voz Online Gratis**.

## 🔗 Links de acceso

* **Aplicación principal:** https://aristides1000.github.io/texto-a-voz-online-gratis/
* **Repositorio de la app:** https://github.com/aristides1000/texto-a-voz-online-gratis
* **Catálogo JSON en vivo:** https://aristides1000.github.io/libros-txt-vol1/data/books_index.json
* **URL base de libros (`.txt`):** https://aristides1000.github.io/libros-txt-vol1/books/
* **Repositorio en GitHub:** https://github.com/aristides1000/libros-txt-vol1

## 🏗️ Estructura del repositorio

```text
libros-txt-vol1/
├── .github/workflows/deploy.yml    # Despliegue en GitHub Pages
├── books/                          # Archivos .txt listos para lectura TTS
│   ├── animal-farm--george-orwell--1945.txt
│   ├── huasipungo--jorge-icaza.txt
│   └── loving-what-is.txt
├── data/
│   └── books_index.json            # Índice de libros consumido por el frontend React
├── scripts/
│   ├── run_clean_loop.sh           # Orquestador completo (convertir, limpiar IA, verificar, unir y publicar)
│   ├── convert_pdfs.py             # Extrae texto de libros compatibles y los divide en chunks_raw/<slug>/
│   ├── clean_with_gemini_api.py    # Limpieza de fragmentos con la API de Gemini
│   ├── verify_chunks.py            # Verificación local de integridad de fragmentos (sin API)
│   └── merge_chunks.py             # Unión de fragmentos limpios en books/<slug>.txt + actualización del índice
├── tests/
│   ├── test_books_index_schema.py  # Valida el esquema de data/books_index.json
│   └── test_convert_pdfs.py        # Pruebas del conversor de libros
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

## 🏷️ Convención de nombres para los libros

Para evitar colisiones entre libros con el mismo título y permitir coincidencia exacta de autor en el frontend, usa **doble guion (`--`)** como separador (puedes copiar este nombre directamente con el botón **`Formato`** en el catálogo de la app):

* **Título + autor:**
  `Huasipungo -- Jorge Icaza.pdf`
* **Título + autor + año (recomendado cuando hay varias ediciones):**
  `Animal Farm -- George Orwell -- 1945.pdf`
* **Solo título (si no se conoce el autor):**
  `Loving What Is.pdf`

## 🚀 Flujo automatizado (recomendado)

Todo el proceso está automatizado en `scripts/run_clean_loop.sh`. No necesitas activar el entorno virtual manualmente ni ejecutar los scripts de Python ni los comandos de Git uno por uno.

1. **Coloca uno o varios libros** en `pdfs_raw/` (carpeta ignorada en Git). Formatos compatibles:
   `.pdf`, `.epub`, `.txt`, `.md`, `.html`, `.htm`, `.xhtml`, `.docx`, `.fb2`, `.rtf`, `.mobi`, `.azw3`.
2. **Asegúrate de tener tus variables de entorno configuradas** a partir de `.env.example` (para la API de Gemini).
3. **Ejecuta el script principal:**
   ```bash
   ./scripts/run_clean_loop.sh
   ```

### Parámetros opcionales

```bash
./scripts/run_clean_loop.sh [SLUG] [MODELO] [DELAY_SEG] [REINTENTO_SEG]
```

| Parámetro | Por defecto | Descripción |
| --- | --- | --- |
| `SLUG` | *(todos los de `chunks_raw/`)* | Procesa únicamente el libro indicado. |
| `MODELO` | `gemini-3.5-flash-lite` | Modelo de Gemini usado para la limpieza. |
| `DELAY_SEG` | `12` | Espera en segundos entre llamadas a la API. |
| `REINTENTO_SEG` | `60` | Espera en segundos antes de reintentar si quedan partes pendientes. |

### ¿Qué hace `run_clean_loop.sh` automáticamente?

1. **Detección de Python:** busca y usa `.venv/bin/python`, `python3` o `python`.
2. **`[1/4]` Extracción y división:** si detecta libros compatibles en `pdfs_raw/`, ejecuta `scripts/convert_pdfs.py` para extraer el texto y dividirlo en `chunks_raw/<slug>/parte_*.txt`.
3. **`[2/4]` Limpieza con IA en bucle:** ejecuta `scripts/clean_with_gemini_api.py` por lotes hasta completar todas las partes en `chunks_edited/<slug>/`. Puedes detenerlo con `Ctrl+C` en cualquier momento y retomar después sin perder progreso.
4. **`[3/4]` Verificación local:** ejecuta `scripts/verify_chunks.py` (sin consumir API) para comprobar la integridad de las partes. Si encuentra observaciones, te pregunta si deseas continuar de todas formas (`[s/N]`).
5. **`[4/4]` Unión, limpieza y publicación:** ejecuta `scripts/merge_chunks.py`, elimina las carpetas temporales `chunks_raw/<slug>` y `chunks_edited/<slug>`, y realiza `git status`, `git add .`, `git commit -m "feat: add <slug> cleaned text"` y `git push`.

Espera 1–2 minutos tras el `git push` para que los cambios se reflejen en el JSON en vivo de GitHub Pages.

## 🧪 Pruebas

```bash
pytest
```

Las pruebas validan el esquema de `data/books_index.json` y el comportamiento de `scripts/convert_pdfs.py`.

## 📦 Formato del catálogo (`data/books_index.json`)

```json
[
  {
    "id": "animal-farm--george-orwell--1945",
    "title": "Animal Farm",
    "author": "George Orwell",
    "category": "General",
    "language": "es",
    "url": "https://aristides1000.github.io/libros-txt-vol1/books/animal-farm--george-orwell--1945.txt",
    "path": "books/animal-farm--george-orwell--1945.txt",
    "words": 28894,
    "chars": 171600,
    "size_kb": 172.1,
    "year": "1945"
  }
]
```

El campo `"year"` es opcional.

## 📝 Licencia

Este proyecto está bajo la licencia especificada en [LICENSE](LICENSE).