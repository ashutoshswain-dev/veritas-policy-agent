from __future__ import annotations

import asyncio
from typing import Any

from mcp import Client
from mcp.server.mcpserver import MCPServer

from veritas.tools.models import ClaimType, MemberPolicyRecord, PayoutBreakdown


def _run_async(coro: Any) -> Any:
    """Execute an async MCP client call safely whether or not a loop is running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class MCPToolRunner:
    """Executes policy & payout tools via a real MCP v2 Client connected to an MCPServer."""

    def __init__(self, server: MCPServer) -> None:
        self.server = server

    async def _call_tool_async(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async with Client(self.server) as client:
            res = await client.call_tool(name, arguments)
        if res.is_error or not isinstance(res.structured_content, dict):
            return {"found": False, "error": f"MCP tool '{name}' failed or returned invalid data."}
        return res.structured_content

    def lookup_member_policy(self, member_id: str) -> MemberPolicyRecord | None:
        payload = _run_async(
            self._call_tool_async("lookup_member_policy", {"member_id": member_id})
        )
        if not payload.get("found") or not isinstance(payload.get("policy"), dict):
            return None
        return MemberPolicyRecord.model_validate(payload["policy"])

    def calculate_policy_payout(
        self,
        *,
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
    ) -> PayoutBreakdown | None:
        payload = _run_async(
            self._call_tool_async(
                "calculate_policy_payout",
                {
                    "member_id": member_id,
                    "claim_date": claim_date,
                    "claim_type": claim_type,
                    "claimed_amount_inr": claimed_amount_inr,
                    "room_days": room_days,
                    "daily_room_rate_inr": daily_room_rate_inr,
                    "is_icu": is_icu,
                    "is_emergency_accident": is_emergency_accident,
                    "is_pre_existing_related": is_pre_existing_related,
                    "is_disputed_ped": is_disputed_ped,
                    "is_named_procedure": is_named_procedure,
                    "is_excluded_procedure": is_excluded_procedure,
                    "delay_hours": delay_hours,
                },
            )
        )
        if not payload.get("found") or not isinstance(payload.get("breakdown"), dict):
            return None
        return PayoutBreakdown.model_validate(payload["breakdown"])
