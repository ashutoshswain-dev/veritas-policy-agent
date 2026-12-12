import asyncio
from datetime import date
from pathlib import Path

import pytest
from mcp import Client

from veritas.tools.calculator import calculate_claim_payout
from veritas.tools.db import PolicyDatabase
from veritas.tools.mcp_server import create_mcp_server
from veritas.tools.models import PayoutCalculationRequest


@pytest.fixture()
def seeded_db(tmp_path: Path) -> PolicyDatabase:
    db = PolicyDatabase(tmp_path / "test_claims.db")
    db.seed_sample_data()
    return db


def test_pol204_room_rent_cap_and_deductible(seeded_db: PolicyDatabase) -> None:
    member = seeded_db.get_member_policy("MEM-1001")
    assert member is not None
    req = PayoutCalculationRequest(
        member_id="MEM-1001",
        claim_date=date(2026, 6, 1),
        claim_type="hospitalization",
        claimed_amount_inr=80000.0,
        room_days=4,
        daily_room_rate_inr=7000.0,
        is_icu=False,
    )
    res = calculate_claim_payout(member, req)
    assert res.eligible is True
    assert res.room_rent_disallowed_inr == 8000.0
    assert res.deductible_applied_inr == 10000.0
    assert res.copay_applied_inr == 0.0
    assert res.approved_payout_inr == 62000.0
    assert res.requires_human_approval is False


def test_pol204_senior_copay_and_high_value_hitl_gate(seeded_db: PolicyDatabase) -> None:
    member = seeded_db.get_member_policy("MEM-1002")
    assert member is not None
    req = PayoutCalculationRequest(
        member_id="MEM-1002",
        claim_date=date(2026, 6, 1),
        claim_type="hospitalization",
        claimed_amount_inr=250000.0,
    )
    res = calculate_claim_payout(member, req)
    assert res.eligible is True
    assert res.deductible_applied_inr == 0.0
    assert res.copay_applied_inr == 37500.0
    assert res.approved_payout_inr == 212500.0
    assert res.requires_human_approval is True
    assert any("150,000" in reason for reason in res.escalation_reasons)


def test_pol204_initial_waiting_period_vs_accident_waiver(seeded_db: PolicyDatabase) -> None:
    member = seeded_db.get_member_policy("MEM-1003")
    assert member is not None

    planned = PayoutCalculationRequest(
        member_id="MEM-1003",
        claim_date=date(2026, 12, 10),
        claim_type="hospitalization",
        claimed_amount_inr=45000.0,
        is_emergency_accident=False,
    )
    planned_res = calculate_claim_payout(member, planned)
    assert planned_res.eligible is False
    assert "30-day" in (planned_res.denial_reason or "")

    accident = planned.model_copy(update={"is_emergency_accident": True})
    accident_res = calculate_claim_payout(member, accident)
    assert accident_res.eligible is True
    assert accident_res.deductible_applied_inr == 0.0
    assert accident_res.approved_payout_inr == 45000.0


def test_pol204_ped_waiting_period_and_expired_policy(seeded_db: PolicyDatabase) -> None:
    active_member = seeded_db.get_member_policy("MEM-1001")
    expired_member = seeded_db.get_member_policy("MEM-1005")
    assert active_member is not None and expired_member is not None

    ped_res = calculate_claim_payout(
        active_member,
        PayoutCalculationRequest(
            member_id="MEM-1001",
            claim_date=date(2026, 6, 1),
            claim_type="hospitalization",
            claimed_amount_inr=50000.0,
            is_pre_existing_related=True,
        ),
    )
    assert ped_res.eligible is False
    assert "24-month" in (ped_res.denial_reason or "")

    expired_res = calculate_claim_payout(
        expired_member,
        PayoutCalculationRequest(
            member_id="MEM-1005",
            claim_date=date(2026, 6, 1),
            claim_type="hospitalization",
            claimed_amount_inr=20000.0,
        ),
    )
    assert expired_res.eligible is False
    assert "not active" in (expired_res.denial_reason or "")


def test_pol309_travel_delay_and_overseas_medical(seeded_db: PolicyDatabase) -> None:
    member = seeded_db.get_member_policy("MEM-1004")
    assert member is not None

    short_delay = calculate_claim_payout(
        member,
        PayoutCalculationRequest(
            member_id="MEM-1004",
            claim_date=date(2026, 7, 15),
            claim_type="trip_delay",
            claimed_amount_inr=12000.0,
            delay_hours=5.0,
        ),
    )
    assert short_delay.eligible is False

    long_delay = calculate_claim_payout(
        member,
        PayoutCalculationRequest(
            member_id="MEM-1004",
            claim_date=date(2026, 7, 15),
            claim_type="trip_delay",
            claimed_amount_inr=20000.0,
            delay_hours=8.0,
        ),
    )
    assert long_delay.eligible is True
    assert long_delay.approved_payout_inr == 15000.0

    overseas = calculate_claim_payout(
        member,
        PayoutCalculationRequest(
            member_id="MEM-1004",
            claim_date=date(2026, 7, 15),
            claim_type="overseas_medical",
            claimed_amount_inr=200000.0,
        ),
    )
    assert overseas.eligible is True
    assert overseas.deductible_applied_inr == 5000.0
    assert overseas.approved_payout_inr == 195000.0
    assert overseas.requires_human_approval is True


def test_mcp_server_registers_and_executes_tools(seeded_db: PolicyDatabase) -> None:
    server = create_mcp_server(seeded_db)

    async def _exercise_mcp() -> None:
        async with Client(server) as client:
            listed = await client.list_tools()
            tool_names = {tool.name for tool in listed.tools}
            assert {
                "lookup_member_policy",
                "get_member_claim_history",
                "calculate_policy_payout",
            }.issubset(tool_names)

            result = await client.call_tool(
                "calculate_policy_payout",
                {
                    "member_id": "MEM-1001",
                    "claim_date": "2026-06-01",
                    "claim_type": "hospitalization",
                    "claimed_amount_inr": 80000.0,
                    "room_days": 4,
                    "daily_room_rate_inr": 7000.0,
                },
            )
            assert result.is_error is False
            assert result.structured_content is not None
            assert result.structured_content["breakdown"]["approved_payout_inr"] == 62000.0

    asyncio.run(_exercise_mcp())
