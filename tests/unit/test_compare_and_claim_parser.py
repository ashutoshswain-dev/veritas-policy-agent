from __future__ import annotations

from datetime import date
from pathlib import Path

from veritas.agent.graph import build_policy_agent_graph
from veritas.agent.llm import DeterministicRuleLLM
from veritas.ingestion.chunker import load_policy_corpus
from veritas.ingestion.claim_parser import (
    format_deduction_ledger_markdown,
    parse_claim_bill_pdf_bytes,
    parse_claim_bill_text,
)
from veritas.retrieval.embedder import DeterministicHashEmbedder
from veritas.retrieval.hybrid import HybridRetriever
from veritas.tools.calculator import calculate_claim_payout
from veritas.tools.db import PolicyDatabase
from veritas.tools.models import PayoutCalculationRequest


def _build_multiline_pdf(lines: list[str]) -> bytes:
    """Build a valid single-page PDF with multiple extractable text lines."""
    ops = ["BT", "/F1 11 Tf", "72 740 Td", "15 TL"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            ops.append(f"({escaped}) Tj")
        else:
            ops.append(f"T* ({escaped}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("ascii")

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


def test_compare_intent_routes_retrieves_both_policies_and_cites_every_row(tmp_path: Path) -> None:
    chunks = load_policy_corpus(Path("data/policies"))
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())
    db = PolicyDatabase(tmp_path / "claims.db")
    db.seed_sample_data()
    llm = DeterministicRuleLLM()

    route = llm.route_query("Compare waiting periods and caps between POL-204 and POL-309")
    assert route.intent == "compare"
    assert route.policy_codes == ["POL-204", "POL-309"]

    graph = build_policy_agent_graph(retriever=retriever, db=db, llm=llm)
    result = graph.invoke(
        {"query": "Compare waiting periods and caps between POL-204 and POL-309"},
        config={"configurable": {"thread_id": "cmp-unit-1"}},
    )
    final = result["final_answer"]
    assert final is not None
    assert not final.abstained
    cited_docs = {c.doc_id for c in final.citations}
    assert {"POL-204", "POL-309"}.issubset(cited_docs)
    assert "| Clause / Dimension |" in final.answer
    table_rows = [
        ln
        for ln in final.answer.splitlines()
        if ln.startswith("| **")
    ]
    assert len(table_rows) >= 1
    for row in table_rows:
        assert "POL-204::" in row or "POL-309::" in row


def test_claim_bill_parser_extracts_fields_and_computes_deductions(tmp_path: Path) -> None:
    bill_lines = [
        "APOLLO HOSPITAL INVOICE",
        "Member ID: MEM-1001",
        "Policy Code: POL-204",
        "Admission Date: 2026-06-15",
        "Room Category: Standard",
        "Room Days: 4",
        "Room Rate/Day: INR 8,000",
        "Room Charges: INR 32,000",
        "Surgery & OT Charges: INR 60,000",
        "Pharmacy & Diagnostics: INR 18,000",
        "Total Billed Amount: INR 110,000",
    ]
    parsed_text = parse_claim_bill_text("\n".join(bill_lines))
    assert parsed_text.member_id == "MEM-1001"
    assert parsed_text.policy_code == "POL-204"
    assert parsed_text.claim_date == date(2026, 6, 15)
    assert parsed_text.room_category == "standard"
    assert parsed_text.room_days == 4
    assert parsed_text.daily_room_rate_inr == 8000.0
    assert parsed_text.total_billed_inr == 110000.0
    assert len(parsed_text.line_items) == 3

    pdf_bytes = _build_multiline_pdf(bill_lines)
    parsed_pdf = parse_claim_bill_pdf_bytes(pdf_bytes)
    assert parsed_pdf.member_id == "MEM-1001"
    assert parsed_pdf.total_billed_inr == 110000.0

    db = PolicyDatabase(tmp_path / "claims.db")
    db.seed_sample_data()
    member = db.get_member_policy("MEM-1001")
    assert member is not None

    # POL-204 standard room cap = 1% of 500,000 = 5,000/day -> 4 * (8000 - 5000) = 12,000 disallowed
    # Remaining = 98,000; deductible = 10,000 -> Net = 88,000
    payout = calculate_claim_payout(
        member,
        PayoutCalculationRequest(
            member_id=member.member_id,
            claim_date=parsed_pdf.claim_date,
            claim_type=parsed_pdf.claim_type,
            claimed_amount_inr=parsed_pdf.total_billed_inr,
            room_days=parsed_pdf.room_days,
            daily_room_rate_inr=parsed_pdf.daily_room_rate_inr,
            is_icu=parsed_pdf.is_icu,
        ),
    )
    assert payout.room_rent_disallowed_inr == 12000.0
    assert payout.deductible_applied_inr == 10000.0
    assert payout.approved_payout_inr == 88000.0
    md = format_deduction_ledger_markdown(parsed_pdf, payout, [])
    assert "INR 110,000.00" in md
    assert "INR 88,000.00" in md
