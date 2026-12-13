from pathlib import Path

from fastapi.testclient import TestClient

from veritas.agent.llm import DeterministicRuleLLM
from veritas.api.app import create_app
from veritas.retrieval.embedder import DeterministicHashEmbedder

CLAIMANT_HEADERS = {"X-API-Key": "clk_claimant_demo_key"}
ADMIN_HEADERS = {"X-API-Key": "adk_admin_demo_key"}


def _build_minimal_pdf(text: str) -> bytes:
    """Build a valid single-page PDF containing extractable ASCII text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    header = b"%PDF-1.4\n"
    offsets: list[int] = []
    body = bytearray()
    cursor = len(header)
    for obj in objects:
        offsets.append(cursor)
        body.extend(obj)
        cursor += len(obj)

    xref_offset = cursor
    xref_lines = [f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")]
    for off in offsets:
        xref_lines.append(f"{off:010d} 00000 n \n".encode("ascii"))

    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")
    return header + bytes(body) + b"".join(xref_lines) + trailer


def test_admin_pdf_ingest_deduplicates_and_updates_live_search(tmp_path: Path) -> None:
    policies_copy = tmp_path / "policies"
    policies_copy.mkdir()
    for src_md in Path("data/policies").glob("*.md"):
        (policies_copy / src_md.name).write_text(src_md.read_text(encoding="utf-8"))

    api = create_app(
        policies_dir=policies_copy,
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )

    pdf_bytes = _build_minimal_pdf(
        "POL-610 Marine Cargo Transit Protection reimburses container piracy up to INR 950000."
    )
    form_data = {
        "doc_id": "POL-610",
        "title": "Veritas Marine Cargo Transit Protection",
        "category": "marine_insurance",
        "effective_date": "2026-02-01",
    }

    with TestClient(api) as client:
        # Claimant role is blocked (403)
        forbidden = client.post(
            "/v1/policies/ingest/pdf",
            headers=CLAIMANT_HEADERS,
            data=form_data,
            files={"file": ("pol_610.pdf", pdf_bytes, "application/pdf")},
        )
        assert forbidden.status_code == 403

        # Admin first upload indexes the PDF
        first = client.post(
            "/v1/policies/ingest/pdf",
            headers=ADMIN_HEADERS,
            data=form_data,
            files={"file": ("pol_610.pdf", pdf_bytes, "application/pdf")},
        )
        assert first.status_code == 200
        assert first.json()["doc_id"] == "POL-610"
        assert first.json()["deduplicated"] is False
        assert first.json()["chunks_added"] == 1

        # Re-uploading identical PDF deduplicates via SHA-256
        second = client.post(
            "/v1/policies/ingest/pdf",
            headers=ADMIN_HEADERS,
            data=form_data,
            files={"file": ("pol_610.pdf", pdf_bytes, "application/pdf")},
        )
        assert second.status_code == 200
        assert second.json()["deduplicated"] is True
        assert second.json()["chunks_added"] == 0

        # Invalid/corrupted PDF returns 400
        bad = client.post(
            "/v1/policies/ingest/pdf",
            headers=ADMIN_HEADERS,
            data={**form_data, "doc_id": "POL-611"},
            files={"file": ("corrupt.pdf", b"not-a-valid-pdf", "application/pdf")},
        )
        assert bad.status_code == 400

        # Newly ingested PDF is immediately searchable via /v1/query
        q_resp = client.post(
            "/v1/query",
            headers=CLAIMANT_HEADERS,
            json={"query": "What is the container piracy reimbursement limit in POL-610?"},
        )
        assert q_resp.status_code == 200
        citations = [c["doc_id"] for c in q_resp.json()["final_answer"]["citations"]]
        assert "POL-610" in citations
