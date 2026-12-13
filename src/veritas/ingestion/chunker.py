from __future__ import annotations

import io
import os
import re
from pathlib import Path
from typing import Any

from veritas.ingestion.models import DocumentMetadata, PolicyChunk

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")


def parse_frontmatter(raw_content: str, source_path: str) -> tuple[DocumentMetadata, str]:
    """Extract simple key: value YAML frontmatter and return (metadata, body)."""
    lines = raw_content.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"Missing YAML frontmatter in {source_path}")

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break

    if end_idx is None:
        raise ValueError(f"Unterminated YAML frontmatter in {source_path}")

    meta_dict: dict[str, str] = {"source_path": source_path}
    for line in lines[1:end_idx]:
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta_dict[key.strip()] = value.strip()

    body = "\n".join(lines[end_idx + 1 :]).strip()
    return DocumentMetadata(**meta_dict), body


_DEFAULT_POLICY_VISION_PROMPT = (
    "Extract all text, headings, section numbers, tables, and coverage/exclusion rules from "
    "these scanned insurance policy pages as clean Markdown."
)


def render_pdf_pages_to_png(pdf_bytes: bytes, max_pages: int = 5) -> list[bytes]:
    """Render PDF pages to PNG bytes using pypdfium2 or pdf2image if available."""
    try:
        import pypdfium2 as pdfium  # type: ignore[import-not-found]

        doc = pdfium.PdfDocument(pdf_bytes)
        pngs: list[bytes] = []
        for idx in range(min(len(doc), max_pages)):
            page = doc[idx]
            bitmap = page.render(scale=2.0)
            pil_img = bitmap.to_pil()
            buf = io.BytesIO()
            pil_img.save(buf, format="PNG")
            pngs.append(buf.getvalue())
        if pngs:
            return pngs
    except ImportError:
        pass

    try:
        from pdf2image import convert_from_bytes  # type: ignore[import-not-found]

        images = convert_from_bytes(pdf_bytes, first_page=1, last_page=max_pages)
        pngs = []
        for img in images:
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            pngs.append(buf.getvalue())
        if pngs:
            return pngs
    except ImportError:
        pass

    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        embedded: list[bytes] = []
        for page in reader.pages[:max_pages]:
            for img in getattr(page, "images", []):
                if getattr(img, "data", None):
                    embedded.append(bytes(img.data))
        return embedded
    except Exception:
        return []


def extract_text_via_gemini_vision(
    page_images: list[bytes],
    prompt: str = _DEFAULT_POLICY_VISION_PROMPT,
    api_key: str | None = None,
    model: str = "gemini-2.5-flash",
) -> str:
    """Extract structured text from rendered PDF page images using Gemini multimodal vision."""
    from google import genai
    from google.genai import types

    resolved_key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
    if not resolved_key:
        raise ValueError("GEMINI_API_KEY must be set for multimodal vision extraction.")

    client = genai.Client(api_key=resolved_key)
    parts: list[Any] = [prompt]
    for img_bytes in page_images:
        parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/png"))
    response = client.models.generate_content(model=model, contents=parts)
    return (getattr(response, "text", None) or "").strip()


def extract_pdf_bytes(pdf_bytes: bytes, *, vision_prompt: str | None = None) -> str:
    """Extract page-tagged text from raw PDF bytes, with multimodal vision fallback."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if not pdf_bytes:
        raise ValueError("Uploaded PDF file is empty.")

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except PdfReadError as exc:
        raise ValueError(f"Invalid or corrupted PDF file: {exc}") from exc

    pages: list[str] = []
    total_chars = 0
    for idx, page in enumerate(reader.pages, start=1):
        extracted = (page.extract_text() or "").strip()
        if extracted:
            total_chars += len(extracted)
            pages.append(f"## Page {idx}\n{extracted}")

    if total_chars < 20:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError(
                "Uploaded PDF contains no extractable text (< 20 chars; likely scanned/"
                "image-only). Configure GEMINI_API_KEY to enable multimodal vision extraction."
            )
        page_images = render_pdf_pages_to_png(pdf_bytes)
        if not page_images:
            raise ValueError(
                "Uploaded PDF appears scanned/image-only, but no PDF-to-image renderer "
                "(pypdfium2/pdf2image) or embedded page image is available."
            )
        vision_text = extract_text_via_gemini_vision(
            page_images,
            prompt=vision_prompt or _DEFAULT_POLICY_VISION_PROMPT,
            api_key=api_key,
        )
        if not vision_text:
            raise ValueError("Multimodal vision extraction returned empty text.")
        return _structure_pdf_headings(vision_text)

    return _structure_pdf_headings("\n\n".join(pages))


def _structure_pdf_headings(raw_text: str) -> str:
    """Promote numbered or uppercase PDF section lines into Markdown headings."""
    out: list[str] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            out.append("")
            continue
        if re.match(r"^(?:SECTION|ARTICLE|PART)\s+[0-9IVXLC]+\b", stripped, re.IGNORECASE):
            out.append(f"## {stripped}")
        elif re.match(r"^\d+\.\d+(?:\.\d+)?\s+[A-Z][A-Za-z0-9\s,&()-]{2,80}$", stripped):
            out.append(f"### {stripped}")
        elif re.match(r"^\d+\.\s+[A-Z][A-Za-z0-9\s,&()-]{2,80}$", stripped):
            out.append(f"## {stripped}")
        elif (
            stripped.isupper()
            and 4 <= len(stripped) <= 70
            and sum(ch.isalpha() for ch in stripped) >= 4
        ):
            out.append(f"## {stripped.title()}")
        else:
            out.append(stripped)
    return "\n".join(out)


def extract_pdf_text(pdf_path: Path | str) -> str:
    """Extract page-tagged text from a PDF file using pypdf."""
    return extract_pdf_bytes(Path(pdf_path).read_bytes())


def _window_words(text: str, max_words: int, overlap_words: int) -> list[str]:
    """Split text into overlapping word windows while guaranteeing forward progress."""
    if max_words <= 0:
        raise ValueError("max_words must be > 0")
    if overlap_words < 0 or overlap_words >= max_words:
        raise ValueError("overlap_words must satisfy 0 <= overlap_words < max_words")

    words = text.split()
    if not words:
        return []
    if len(words) <= max_words:
        return [" ".join(words)]

    chunks: list[str] = []
    step = max_words - overlap_words
    for start in range(0, len(words), step):
        window = words[start : start + max_words]
        chunks.append(" ".join(window))
        if start + max_words >= len(words):
            break
    return chunks


def chunk_markdown_document(
    raw_content: str,
    source_path: str,
    max_words: int = 120,
    overlap_words: int = 20,
) -> list[PolicyChunk]:
    """Parse a policy Markdown file into structure-aware, citation-ready chunks."""
    metadata, body = parse_frontmatter(raw_content, source_path=source_path)

    heading_stack: list[tuple[int, str]] = []
    sections: list[tuple[str, str]] = []
    buffer: list[str] = []

    def flush_buffer() -> None:
        section_text = "\n".join(buffer).strip()
        if section_text:
            section_path = " > ".join(title for _, title in heading_stack) or "General"
            sections.append((section_path, section_text))
        buffer.clear()

    for line in body.splitlines():
        match = _HEADING_RE.match(line)
        if match:
            flush_buffer()
            level = len(match.group(1))
            title = match.group(2)
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
        else:
            buffer.append(line)

    flush_buffer()

    policy_chunks: list[PolicyChunk] = []
    chunk_counter = 1
    for section_path, section_text in sections:
        windows = _window_words(section_text, max_words=max_words, overlap_words=overlap_words)
        for window_text in windows:
            contextualized_text = (
                f"[{metadata.doc_id}] {metadata.title} | {section_path}\n{window_text}"
            )
            policy_chunks.append(
                PolicyChunk(
                    chunk_id=f"{metadata.doc_id}::{chunk_counter:04d}",
                    doc_id=metadata.doc_id,
                    title=metadata.title,
                    category=metadata.category,
                    section_path=section_path,
                    text=contextualized_text,
                    raw_text=window_text,
                    word_count=len(window_text.split()),
                )
            )
            chunk_counter += 1

    return policy_chunks


def load_policy_corpus(
    policies_dir: Path,
    max_words: int = 120,
    overlap_words: int = 20,
) -> list[PolicyChunk]:
    """Load and chunk all .md policy files deterministically sorted by filename."""
    chunks: list[PolicyChunk] = []
    for md_file in sorted(policies_dir.glob("*.md")):
        raw = md_file.read_text(encoding="utf-8")
        chunks.extend(
            chunk_markdown_document(
                raw_content=raw,
                source_path=str(md_file),
                max_words=max_words,
                overlap_words=overlap_words,
            )
        )
    return chunks
