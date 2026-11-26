import os
from pathlib import Path

def load_document(file_path: str) -> str:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Файл не найден: {file_path}")

    ext = path.suffix.lower()

    if ext in [".md", ".markdown", ".txt", ".rst"]:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    elif ext == ".pdf":
        return _load_pdf(path)

    elif ext in [".docx", ".doc"]:
        return _load_docx(path)

    else:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception as e:
            raise ValueError(f"Неподдерживаемый формат файла: {ext}. Ошибка: {e}")

def _load_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        text_parts = []
        for i, page in enumerate(reader.pages):
            page_text = page.extract_text()
            if page_text:
                text_parts.append(f"--- Страница {i + 1} ---\n{page_text}")
        return "\n\n".join(text_parts)
    except Exception as e:
        raise RuntimeError(f"Ошибка чтения PDF файла: {e}")

def _load_docx(path: Path) -> str:
    try:
        import docx
        doc = docx.Document(str(path))
        full_text = []
        for para in doc.paragraphs:
            if para.text.strip():
                full_text.append(para.text)
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    full_text.append(row_text)
        return "\n\n".join(full_text)
    except Exception as e:
        raise RuntimeError(f"Ошибка чтения DOCX файла: {e}")
