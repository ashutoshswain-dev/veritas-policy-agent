from pathlib import Path

import pytest

from veritas.ingestion.chunker import (
    chunk_markdown_document,
    load_policy_corpus,
    parse_frontmatter,
)

SAMPLE_DOC = """---
doc_id: POL-999
title: Sample Test Policy
effective_date: 2026-01-01
category: test
---

# Section 1: Main
## 1.1 Rule A
Alpha beta gamma delta epsilon zeta eta theta iota kappa.

## 1.2 Rule B
One two three four five six seven eight nine ten eleven twelve.
"""


def test_parse_frontmatter_extracts_metadata() -> None:
    meta, body = parse_frontmatter(SAMPLE_DOC, source_path="sample.md")
    assert meta.doc_id == "POL-999"
    assert meta.category == "test"
    assert "# Section 1: Main" in body


def test_parse_frontmatter_raises_when_missing() -> None:
    with pytest.raises(ValueError, match="Missing YAML frontmatter"):
        parse_frontmatter("# No header here", source_path="bad.md")


def test_chunker_preserves_heading_hierarchy_and_ids() -> None:
    chunks = chunk_markdown_document(
        SAMPLE_DOC, source_path="sample.md", max_words=50, overlap_words=5
    )
    assert len(chunks) == 2
    assert chunks[0].chunk_id == "POL-999::0001"
    assert chunks[0].section_path == "Section 1: Main > 1.1 Rule A"
    assert chunks[1].section_path == "Section 1: Main > 1.2 Rule B"
    assert "[POL-999]" in chunks[0].text


def test_chunker_splits_long_section_with_overlap() -> None:
    chunks = chunk_markdown_document(
        SAMPLE_DOC, source_path="sample.md", max_words=6, overlap_words=2
    )
    # Rule A (10 words) -> 2 windows (0..6, 4..10)
    # Rule B (12 words) -> 3 windows (0..6, 4..10, 8..12)
    rule_a_chunks = [c for c in chunks if "1.1 Rule A" in c.section_path]
    assert len(rule_a_chunks) == 2
    assert rule_a_chunks[0].raw_text.split()[-2:] == rule_a_chunks[1].raw_text.split()[:2]


def test_invalid_overlap_raises_value_error() -> None:
    with pytest.raises(ValueError, match="overlap_words"):
        chunk_markdown_document(
            SAMPLE_DOC, source_path="sample.md", max_words=10, overlap_words=10
        )


def test_load_policy_corpus_loads_seeded_policies() -> None:
    corpus_dir = Path("data/policies")
    chunks = load_policy_corpus(corpus_dir)
    doc_ids = {c.doc_id for c in chunks}
    assert {"POL-204", "POL-309"}.issubset(doc_ids)
    assert all(c.word_count > 0 for c in chunks)


def test_extract_pdf_text_reads_generated_pdf(tmp_path: Path) -> None:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    from veritas.ingestion.chunker import extract_pdf_text

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 50 700 Td (POL-204 ICU cap INR 10000) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)

    pdf_file = tmp_path / "sample_policy.pdf"
    with pdf_file.open("wb") as fh:
        writer.write(fh)

    extracted = extract_pdf_text(pdf_file)
    assert "## Page 1" in extracted
    assert "POL-204 ICU cap INR 10000" in extracted
