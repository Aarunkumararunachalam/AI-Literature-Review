from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.core.config import settings
from app.core.security import sanitize_untrusted_text

logger = logging.getLogger(__name__)


class PDFValidationError(ValueError):
    """Raised when an uploaded PDF fails validation or cannot be processed."""


class PDFExtractionService:
    """Validates PDF files and extracts page-level text and bibliographic cues via lazy-loaded PyMuPDF."""

    @staticmethod
    def validate_pdf_bytes(content: bytes, filename: str) -> None:
        if not filename.lower().endswith(".pdf"):
            raise PDFValidationError(f"'{filename}' is not a PDF file (.pdf extension required).")
        if not content:
            raise PDFValidationError(f"'{filename}' is empty (0 bytes).")
        if len(content) > settings.max_upload_bytes:
            raise PDFValidationError(
                f"'{filename}' exceeds the maximum allowed size of {settings.effective_max_upload_mb} MB."
            )
        if not content[:1024].lstrip().startswith(b"%PDF"):
            raise PDFValidationError(f"'{filename}' does not have a valid PDF file header.")

    def extract_from_bytes(self, content: bytes, filename: str) -> Dict[str, Any]:
        import fitz  # PyMuPDF (lazy-loaded to reduce idle RAM on Render Free)

        self.validate_pdf_bytes(content, filename)

        try:
            doc = fitz.open(stream=content, filetype="pdf")
        except Exception as exc:
            raise PDFValidationError(f"'{filename}' appears corrupted and could not be opened: {exc}") from exc

        try:
            if doc.needs_pass:
                raise PDFValidationError(
                    f"'{filename}' is password-protected. Please upload an unlocked PDF."
                )

            page_count = len(doc)
            if page_count == 0:
                raise PDFValidationError(f"'{filename}' contains zero pages.")
            if page_count > settings.MAX_PDF_PAGES:
                raise PDFValidationError(
                    f"'{filename}' has {page_count} pages, exceeding the limit of {settings.MAX_PDF_PAGES} pages."
                )

            pages: List[Dict[str, Any]] = []
            full_text_parts: List[str] = []

            for idx in range(page_count):
                page = doc.load_page(idx)
                raw_page_text = page.get_text("text") or ""
                cleaned = sanitize_untrusted_text(raw_page_text)
                pages.append({"page_number": idx + 1, "text": cleaned})
                if cleaned:
                    full_text_parts.append(f"[Page {idx + 1}]\n{cleaned}")

            full_text = "\n\n".join(full_text_parts).strip()
            total_chars = sum(len(p["text"]) for p in pages)
            ocr_used = False
            status = "extracted"
            status_message = "Text extracted successfully."

            # Detect scanned PDFs without selectable text
            if total_chars < 80:
                if settings.ENABLE_OCR_FALLBACK:
                    ocr_pages, ocr_ok = self._try_ocr(doc)
                    if ocr_ok:
                        pages = ocr_pages
                        full_text = "\n\n".join(
                            f"[Page {p['page_number']}]\n{p['text']}" for p in pages if p["text"]
                        ).strip()
                        total_chars = sum(len(p["text"]) for p in pages)
                        ocr_used = True
                        status = "extracted"
                        status_message = "Scanned PDF processed using OCR."
                if not ocr_used and total_chars < 80:
                    status = "ocr_required"
                    status_message = (
                        "This PDF appears to be a scanned image without selectable text. "
                        "OCR is required to analyze its full content."
                    )

            metadata = doc.metadata or {}
            extracted_title = self._infer_title(metadata.get("title"), pages, filename)
            extracted_authors = self._parse_authors(metadata.get("author"))
            abstract = self._extract_section_abstract(full_text)
            keywords = self._extract_keywords(full_text)
            references = self._extract_references(full_text)

            return {
                "title": extracted_title,
                "authors": extracted_authors,
                "page_count": page_count,
                "pages": pages,
                "full_text": full_text,
                "abstract": abstract,
                "keywords": keywords,
                "references_text": references,
                "extracted_text_status": status,
                "status_message": status_message,
                "ocr_used": ocr_used,
                "char_count": total_chars,
            }
        finally:
            doc.close()

    @staticmethod
    def _try_ocr(doc: fitz.Document) -> Tuple[List[Dict[str, Any]], bool]:
        try:
            import io
            from PIL import Image
            import pytesseract

            ocr_pages: List[Dict[str, Any]] = []
            for idx in range(min(len(doc), 25)):
                pix = doc.load_page(idx).get_pixmap(dpi=200)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                text = sanitize_untrusted_text(pytesseract.image_to_string(img))
                ocr_pages.append({"page_number": idx + 1, "text": text})
            total = sum(len(p["text"]) for p in ocr_pages)
            return ocr_pages, total >= 80
        except Exception as exc:
            logger.warning("OCR fallback unavailable or failed: %s", exc)
            return [], False

    @staticmethod
    def _infer_title(meta_title: Optional[str], pages: List[Dict[str, Any]], filename: str) -> str:
        if meta_title and meta_title.strip() and meta_title.strip().lower() not in ("untitled", "document"):
            return re.sub(r"\s+", " ", meta_title.strip())[:300]
        if pages and pages[0]["text"]:
            lines = [ln.strip() for ln in pages[0]["text"].splitlines() if len(ln.strip()) > 10]
            for line in lines[:8]:
                if not re.match(r"^(arxiv|doi|http|vol\.|proceedings|ieee|acm|abstract)", line, re.I):
                    return line[:250]
        return filename.rsplit(".", 1)[0].replace("_", " ").strip()

    @staticmethod
    def _parse_authors(meta_author: Optional[str]) -> List[str]:
        if not meta_author or not meta_author.strip():
            return []
        parts = re.split(r"[;,]\s*|\s+and\s+", meta_author.strip())
        return [p.strip() for p in parts if p.strip() and len(p.strip()) < 100][:20]

    @staticmethod
    def _extract_section_abstract(full_text: str) -> str:
        if not full_text:
            return ""
        match = re.search(
            r"(?:^|\n)\s*(?:abstract|summary)\s*[:\-—]?\s*\n?([\s\S]{80,2500}?)(?:\n\s*(?:1\.?\s+introduction|keywords|index terms|introduction)\b)",
            full_text,
            re.IGNORECASE,
        )
        if match:
            return re.sub(r"\s+", " ", match.group(1)).strip()
        return ""

    @staticmethod
    def _extract_keywords(full_text: str) -> List[str]:
        if not full_text:
            return []
        match = re.search(
            r"(?:keywords|index terms)\s*[:\-—]\s*([^\n]{5,400})",
            full_text,
            re.IGNORECASE,
        )
        if not match:
            return []
        raw = match.group(1)
        items = re.split(r"[,;·•]", raw)
        return [k.strip().rstrip(".") for k in items if 2 <= len(k.strip()) <= 60][:12]

    @staticmethod
    def _extract_references(full_text: str) -> str:
        if not full_text:
            return ""
        match = re.search(
            r"(?:\n|^)\s*(?:references|bibliography)\s*\n([\s\S]{50,15000})$",
            full_text,
            re.IGNORECASE,
        )
        if match:
            return match.group(1).strip()
        return ""

    async def fetch_open_access_pdf(self, pdf_url: str) -> bytes:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(
                pdf_url,
                headers={"User-Agent": "ScholarForge-LiteratureReviewTool/1.0"},
            )
            resp.raise_for_status()
            content = resp.content
            if len(content) > settings.max_upload_bytes:
                raise PDFValidationError(
                    f"Remote PDF exceeds maximum allowed size of {settings.effective_max_upload_mb} MB."
                )
            if not content[:1024].lstrip().startswith(b"%PDF"):
                raise PDFValidationError("Remote URL did not return a valid PDF document (paywall or HTML page).")
            return content


pdf_service = PDFExtractionService()
