# libros-txt-vol1

Repositorio estático (CDN) de libros convertidos a texto plano (`.txt`) y catálogo JSON para la aplicación web **Texto a Voz Online Gratis**.

## Links de acceso

- **Aplicación principal:** https://aristides1000.github.io/texto-a-voz-online-gratis/
- **Repositorio de la app:** https://github.com/aristides1000/texto-a-voz-online-gratis
- **Catálogo JSON en vivo:** https://aristides1000.github.io/libros-txt-vol1/data/books_index.json
- **URL base de libros (`.txt`):** https://aristides1000.github.io/libros-txt-vol1/books/
- **Ejemplo (Loving What Is):** https://aristides1000.github.io/libros-txt-vol1/books/loving-what-is.txt
- **Repositorio en GitHub:** https://github.com/aristides1000/libros-txt-vol1

## Estructura del repositorio

```text
libros-txt-vol1/
├── books/                  # Archivos .txt generados (servidos por GitHub Pages)
├── data/
│   └── books_index.json    # Índice de libros que consume la aplicación React
├── pdfs_raw/               # Carpeta temporal para PDFs originales (ignorada en Git)
├── scripts/
│   └── convert_pdfs.py     # Script de conversión PDF -> TXT + metadatos
├── .gitignore
└── README.md
```

## Convención de nombres para los PDFs

Para distinguir varios libros con el mismo título (por ejemplo, distintas obras o ediciones de *Huasipungo*), usa **doble guion (`--`)** como separador en el nombre del archivo PDF dentro de `pdfs_raw/`:

- **Caso normal (título + autor):**
  `Huasipungo -- Jorge Icaza.pdf`
- **Si hay varias ediciones del mismo autor (título + autor + año):**
  `Huasipungo (Estudio Literario) -- Liliana Ramirez -- 2001.pdf`
  `Huasipungo (Estudio Literario) -- Liliana Ramirez -- 2003.pdf`
- **Si no conoces el autor (sigue funcionando igual que antes):**
  `Loving What Is.pdf`

El doble guion (`--`) evita confusiones si un título o apellido lleva un guion normal. Además, al usar este formato, `scripts/convert_pdfs.py` ya no depende de que los metadatos del PDF vengan bien escritos ni de lo que devuelva Open Library.

## Cómo agregar nuevos libros

1. **Coloca los archivos `.pdf`** dentro de la carpeta `pdfs_raw/` siguiendo la convención de nombres anterior (por ejemplo: `Huasipungo -- Jorge Icaza.pdf`).

2. **Activa el entorno virtual de Python** (en la raíz del proyecto):
   ```bash
   source .venv/bin/activate
   ```
   *(Si aún no lo has creado: `python3 -m venv .venv && source .venv/bin/activate && pip install pypdf`)*

3. **Ejecuta el script de conversión:**
   ```bash
   python3 scripts/convert_pdfs.py
   ```
   El script automáticamente:
   - Extrae y limpia el texto del PDF hacia `books/<slug>.txt` (usando `titulo--autor` y `--año` si se incluyeron).
   - Toma el autor (y el año opcional) del nombre del archivo; si se omite el autor, intenta detectarlo leyendo los metadatos del PDF o consultando Open Library.
   - Actualiza `data/books_index.json` conservando los libros que ya estaban registrados.
   - Elimina el PDF original de `pdfs_raw/` una vez verificada la conversión.

4. **Sal del entorno virtual** (opcional):
   ```bash
   deactivate
   ```

## Cómo publicar los cambios en GitHub Pages

```bash
git status
git add .
git commit -m "feat: agregar nuevos libros al catalogo"
git push
```

GitHub Pages sirve los archivos estáticos directamente desde la rama `main` (`/ root`), por lo que no requiere GitHub Actions. Espera 1 o 2 minutos tras el `git push` para ver los cambios reflejados en el JSON en vivo.

## Formato del catálogo (`data/books_index.json`)

```json
[
  {
    "id": "loving-what-is",
    "title": "Loving What Is",
    "author": "Byron Katie",
    "category": "General",
    "language": "es",
    "url": "[https://aristides1000.github.io/libros-txt-vol1/books/loving-what-is.txt](https://aristides1000.github.io/libros-txt-vol1/books/loving-what-is.txt)",
    "path": "books/loving-what-is.txt",
    "words": 87601,
    "chars": 510079,
    "size_kb": 510.9
  }
]
```
