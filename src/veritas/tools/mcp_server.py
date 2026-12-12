from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from veritas.tools.calculator import calculate_claim_payout
from veritas.tools.db import DEFAULT_DB_PATH, PolicyDatabase
from veritas.tools.models import ClaimType, PayoutCalculationRequest


def create_mcp_server(db: PolicyDatabase) -> MCPServer:
    """Create an MCP v2 server exposing read-only policy lookups and payout math."""
    mcp = MCPServer("veritas-policy-tools")

    @mcp.tool()
    def lookup_member_policy(member_id: str) -> dict[str, Any]:
        """Look up a member's active policy details, deductible usage, and declared PEDs."""
        record = db.get_member_policy(member_id)
        if record is None:
            return {"found": False, "error": f"Member '{member_id}' not found."}
        return {"found": True, "policy": record.model_dump(mode="json")}

    @mcp.tool()
    def get_member_claim_history(member_id: str) -> dict[str, Any]:
        """Retrieve historical claims submitted by a member, newest first."""
        claims = db.get_claim_history(member_id)
        return {
            "member_id": member_id.strip().upper(),
            "count": len(claims),
            "claims": [c.model_dump(mode="json") for c in claims],
        }

    @mcp.tool()
    def calculate_policy_payout(
        member_id: str,
        claim_date: str,
        claim_type: ClaimType,
        claimed_amount_inr: float,
        room_days: int = 0,
        daily_room_rate_inr: float = 0.0,
        is_icu: bool = False,
        is_emergency_accident: bool = False,
        is_pre_existing_related: bool = False,
        is_disputed_ped: bool = False,
        is_named_procedure: bool = False,
        is_excluded_procedure: bool = False,
        delay_hours: float = 0.0,
    ) -> dict[str, Any]:
        """Deterministically adjudicate a claim and return itemized payout + HITL escalation."""
        member = db.get_member_policy(member_id)
        if member is None:
            return {"found": False, "error": f"Member '{member_id}' not found."}

        request = PayoutCalculationRequest(
            member_id=member.member_id,
            claim_date=date.fromisoformat(claim_date),
            claim_type=claim_type,
            claimed_amount_inr=claimed_amount_inr,
            room_days=room_days,
            daily_room_rate_inr=daily_room_rate_inr,
            is_icu=is_icu,
            is_emergency_accident=is_emergency_accident,
            is_pre_existing_related=is_pre_existing_related,
            is_disputed_ped=is_disputed_ped,
            is_named_procedure=is_named_procedure,
            is_excluded_procedure=is_excluded_procedure,
            delay_hours=delay_hours,
        )
        breakdown = calculate_claim_payout(member, request)
        return {"found": True, "breakdown": breakdown.model_dump(mode="json")}

    return mcp


def main(db_path: Path = DEFAULT_DB_PATH) -> None:
    db = PolicyDatabase(db_path)
    db.seed_sample_data()
    server = create_mcp_server(db)
    server.run()


if __name__ == "__main__":
    main()
