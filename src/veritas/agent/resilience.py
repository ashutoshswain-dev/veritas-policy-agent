from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar

from veritas.agent.llm import AgentLLM, DeterministicRuleLLM
from veritas.agent.state import FinalAnswer, RelevanceGrade, RouteDecision
from veritas.ingestion.models import PolicyChunk
from veritas.observability.logging import get_logger, log_event
from veritas.tools.models import PayoutBreakdown

T = TypeVar("T")
logger = get_logger("veritas.resilience")


class ResilientAgentLLM:
    """Wraps a primary LLM with bounded retry + circuit breaker + deterministic fallback."""

    def __init__(
        self,
        primary: AgentLLM,
        fallback: AgentLLM | None = None,
        max_retries: int = 3,
        base_backoff_s: float = 0.25,
        failure_threshold: int = 4,
        reset_timeout_s: float = 30.0,
        on_failover: Callable[[], None] | None = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback or DeterministicRuleLLM()
        self.max_retries = max_retries
        self.base_backoff_s = base_backoff_s
        self.failure_threshold = failure_threshold
        self.reset_timeout_s = reset_timeout_s
        self.on_failover = on_failover

        self._lock = threading.Lock()
        self._consecutive_failures = 0
        self._open_until = 0.0

    def _is_circuit_open(self) -> bool:
        with self._lock:
            if self._consecutive_failures < self.failure_threshold:
                return False
            if time.monotonic() >= self._open_until:
                # Half-open probe: reset counter for a single trial
                self._consecutive_failures = 0
                return False
            return True

    def _record_success(self) -> None:
        with self._lock:
            self._consecutive_failures = 0

    def _record_failure(self) -> None:
        with self._lock:
            self._consecutive_failures += 1
            if self._consecutive_failures >= self.failure_threshold:
                self._open_until = time.monotonic() + self.reset_timeout_s

    def _call_with_resilience(self, op_name: str, fn: Callable[[AgentLLM], T]) -> T:
        if not self._is_circuit_open():
            for attempt in range(self.max_retries + 1):
                try:
                    result = fn(self.primary)
                    self._record_success()
                    return result
                except Exception as exc:
                    self._record_failure()
                    log_event(
                        logger,
                        "llm_primary_attempt_failed",
                        operation=op_name,
                        attempt=attempt + 1,
                        error=str(exc),
                    )
                    if attempt < self.max_retries:
                        if self.base_backoff_s > 0:
                            jitter = random.uniform(0.0, 0.15)
                            time.sleep(self.base_backoff_s * (2**attempt) + jitter)

        if self.on_failover is not None:
            self.on_failover()
        return fn(self.fallback)

    def route_query(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        prior_conversations: list[dict[str, str]] | None = None,
        quoted_turn: dict[str, Any] | None = None,
    ) -> RouteDecision:
        def _call(llm: AgentLLM) -> RouteDecision:
            try:
                return llm.route_query(
                    query,
                    history=history,
                    prior_conversations=prior_conversations,
                    quoted_turn=quoted_turn,
                )
            except TypeError:
                try:
                    return llm.route_query(
                        query, history=history, prior_conversations=prior_conversations
                    )
                except TypeError:
                    try:
                        return llm.route_query(query, history=history)
                    except TypeError:
                        return llm.route_query(query)

        return self._call_with_resilience("route_query", _call)

    def grade_evidence(self, query: str, chunks: list[PolicyChunk]) -> RelevanceGrade:
        return self._call_with_resilience(
            "grade_evidence", lambda llm: llm.grade_evidence(query, chunks)
        )

    def rewrite_followup_query(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        prior_conversations: list[dict[str, str]] | None = None,
        quoted_turn: dict[str, Any] | None = None,
    ) -> str:
        def _call(llm: AgentLLM) -> str:
            fn = getattr(llm, "rewrite_followup_query", None)
            if callable(fn):
                try:
                    return fn(
                        query,
                        history=history,
                        prior_conversations=prior_conversations,
                        quoted_turn=quoted_turn,
                    )
                except TypeError:
                    try:
                        return fn(
                            query, history=history, prior_conversations=prior_conversations
                        )
                    except TypeError:
                        return fn(query, history=history)
            return query

        return self._call_with_resilience("rewrite_followup_query", _call)

    def chat_general(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        available_policies: list[str] | None = None,
        prior_conversations: list[dict[str, str]] | None = None,
        quoted_turn: dict[str, Any] | None = None,
    ) -> FinalAnswer:
        def _call(llm: AgentLLM) -> FinalAnswer:
            fn = getattr(llm, "chat_general", None)
            if callable(fn):
                try:
                    return fn(
                        query,
                        history=history,
                        available_policies=available_policies,
                        prior_conversations=prior_conversations,
                        quoted_turn=quoted_turn,
                    )
                except TypeError:
                    try:
                        return fn(
                            query,
                            history=history,
                            available_policies=available_policies,
                            prior_conversations=prior_conversations,
                        )
                    except TypeError:
                        return fn(query, history=history, available_policies=available_policies)
            return llm.synthesize_answer(query, [], None, history=history)

        return self._call_with_resilience("chat_general", _call)

    def synthesize_answer(
        self,
        query: str,
        chunks: list[PolicyChunk],
        payout: PayoutBreakdown | None,
        history: list[dict[str, str]] | None = None,
        prior_conversations: list[dict[str, str]] | None = None,
        quoted_turn: dict[str, Any] | None = None,
    ) -> FinalAnswer:
        def _call(llm: AgentLLM) -> FinalAnswer:
            try:
                return llm.synthesize_answer(
                    query,
                    chunks,
                    payout,
                    history=history,
                    prior_conversations=prior_conversations,
                    quoted_turn=quoted_turn,
                )
            except TypeError:
                try:
                    return llm.synthesize_answer(
                        query,
                        chunks,
                        payout,
                        history=history,
                        prior_conversations=prior_conversations,
                    )
                except TypeError:
                    try:
                        return llm.synthesize_answer(query, chunks, payout, history=history)
                    except TypeError:
                        return llm.synthesize_answer(query, chunks, payout)

        return self._call_with_resilience("synthesize_answer", _call)
