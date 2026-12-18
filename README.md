# libros-txt-vol1

Repositorio estático (CDN en GitHub Pages) de libros convertidos a texto plano (`.txt`) y catálogo JSON consumido por la aplicación **Texto a Voz Online Gratis**.

## 🔗 Links de acceso

- **Aplicación principal:** https://aristides1000.github.io/texto-a-voz-online-gratis/
- **Repositorio de la app:** https://github.com/aristides1000/texto-a-voz-online-gratis
- **Catálogo JSON en vivo:** https://aristides1000.github.io/libros-txt-vol1/data/books_index.json
- **URL base de libros (`.txt`):** https://aristides1000.github.io/libros-txt-vol1/books/
- **Repositorio en GitHub:** https://github.com/aristides1000/libros-txt-vol1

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
│   ├── clean_with_gemini_api.py    # Limpieza de fragmentos OCR/PDF mediante API de Gemini
│   ├── convert_pdfs.py             # Conversión PDF -> TXT + extracción de metadatos
│   ├── merge_chunks.py             # Unión de fragmentos procesados en un .txt final
│   ├── run_clean_loop.sh           # Ejecución en lote de limpieza de fragmentos
│   └── verify_chunks.py            # Verificación de integridad de fragmentos
├── tests/
│   ├── test_books_index_schema.py  # Valida el esquema de data/books_index.json
│   └── test_convert_pdfs.py        # Pruebas del conversor de PDFs
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

## 🏷️ Convención de nombres para los PDFs

Para evitar colisiones entre libros con el mismo título y permitir coincidencia exacta de autor en el frontend, usa **doble guion (`--`)** como separador (puedes copiar este nombre directamente con el botón **`Formato`** en el catálogo de la app):

- **Título + autor:**
  `Huasipungo -- Jorge Icaza.pdf`
- **Título + autor + año (recomendado cuando hay varias ediciones):**
  `Animal Farm -- George Orwell -- 1945.pdf`
- **Solo título (si no se conoce el autor):**
  `Loving What Is.pdf`

## 📥 Cómo agregar nuevos libros

1. **Coloca los archivos `.pdf`** en la carpeta `pdfs_raw/` (ignorada en Git) siguiendo la convención anterior.
2. **Activa tu entorno virtual de Python:**
   ```bash
   source .venv/bin/activate
   ```
   *(Si aún no existe: `python3 -m venv .venv && source .venv/bin/activate && pip install pypdf`)*
3. **Ejecuta la conversión:**
   ```bash
   python3 scripts/convert_pdfs.py
   ```
   El script extrae y limpia el texto hacia `books/<slug>.txt`, actualiza `data/books_index.json` conservando los libros existentes (incluyendo el campo opcional `year`) y elimina el PDF original de `pdfs_raw/` tras verificar la conversión.
4. *(Opcional)* Si el texto requiere limpieza adicional por OCR, usa los scripts `run_clean_loop.sh`, `clean_with_gemini_api.py`, `verify_chunks.py` y `merge_chunks.py` configurando tus variables a partir de `.env.example`.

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

## 🚀 Publicación en GitHub Pages

```bash
git status
git add .
git commit -m "feat: agregar nuevos libros al catalogo"
git push
```

Espera 1–2 minutos tras el `git push` para que los cambios se reflejen en el JSON en vivo.

## 📝 Licencia

Este proyecto está bajo la licencia especificada en [LICENSE](LICENSE).