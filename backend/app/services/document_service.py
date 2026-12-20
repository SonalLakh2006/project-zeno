from __future__ import annotations

import hashlib
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv", ".json", ".docx", ".pptx", ".png", ".jpg", ".jpeg"}


def _extract_docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            xml_bytes = z.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        texts = [elem.text for elem in root.iter() if elem.tag.endswith("}t") and elem.text]
        return " ".join(texts)[:20000]
    except Exception:
        return ""


def _extract_pdf_text(path: Path) -> tuple[str, str]:
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        chunks = []
        for page in reader.pages[:20]:
            chunks.append(page.extract_text() or "")
        text = "\n".join(chunks).strip()[:20000]
        return (text, "extracted") if text else ("", "extraction_unavailable")
    except Exception:
        return "", "extraction_unavailable"


def _parse_candidate_fields(text: str) -> dict:
    """Heuristically detect candidate subject/score patterns for user verification (never auto-committed)."""
    fields: dict = {}
    if not text:
        return fields
    pct = re.findall(r"(\d{1,3}(?:\.\d+)?)\s*%", text)
    if pct:
        fields["detected_percentages"] = pct[:10]
    gpa = re.findall(r"(?:CGPA|GPA|SGPA)[:\s]*(\d{1,2}\.\d{1,2})", text, flags=re.IGNORECASE)
    if gpa:
        fields["detected_gpa"] = gpa[:5]
    marks = re.findall(r"([A-Za-z][A-Za-z\s]{2,28})[:\s\-]+(\d{1,3})\s*/\s*(\d{2,3})", text)
    if marks:
        fields["detected_subject_scores"] = [
            {"subject": s.strip(), "score": float(sc), "max_score": float(mx)}
            for s, sc, mx in marks[:12]
        ]
    return fields


async def save_and_extract_upload(file: UploadFile) -> dict:
    settings = get_settings()
    filename = Path(file.filename or "upload.bin").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type '{ext}' is not supported. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds the 15 MB upload limit.",
        )

    sha256 = hashlib.sha256(data).hexdigest()
    storage_key = f"{uuid.uuid4().hex}{ext}"
    dest = settings.storage_dir / storage_key
    dest.write_bytes(data)

    extracted_text = ""
    extraction_status = "extraction_unavailable"
    if ext in {".txt", ".md", ".csv", ".json"}:
        extracted_text = data.decode("utf-8", errors="replace")[:20000]
        extraction_status = "extracted"
    elif ext == ".docx":
        extracted_text = _extract_docx_text(dest)
        extraction_status = "extracted" if extracted_text else "extraction_unavailable"
    elif ext == ".pdf":
        extracted_text, extraction_status = _extract_pdf_text(dest)

    fields = _parse_candidate_fields(extracted_text)
    return {
        "original_filename": filename,
        "storage_key": storage_key,
        "content_type": file.content_type or "application/octet-stream",
        "size_bytes": len(data),
        "sha256": sha256,
        "extraction_status": extraction_status,
        "extracted_text": extracted_text,
        "extracted_fields": fields,
    }
