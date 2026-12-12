from pathlib import Path

from fastapi.testclient import TestClient

from veritas.agent.llm import DeterministicRuleLLM
from veritas.agent.resilience import ResilientAgentLLM
from veritas.api.app import create_app
from veritas.retrieval.embedder import DeterministicHashEmbedder

CLAIMANT_HEADERS = {"X-API-Key": "clk_claimant_demo_key"}


class _FlakyLLM(DeterministicRuleLLM):
    def __init__(self, fail_times: int) -> None:
        self.fail_times = fail_times
        self.calls = 0

    def route_query(self, query: str):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("Upstream LLM 503 timeout")
        return super().route_query(query)


def test_resilient_llm_falls_back_after_retries_and_opens_circuit() -> None:
    failovers = 0

    def _on_failover() -> None:
        nonlocal failovers
        failovers += 1

    flaky = _FlakyLLM(fail_times=10)
    resilient = ResilientAgentLLM(
        primary=flaky,
        fallback=DeterministicRuleLLM(),
        max_retries=1,
        base_backoff_s=0.0,
        failure_threshold=2,
        on_failover=_on_failover,
    )

    # First call tries primary twice (2 failures -> circuit opens) then uses fallback
    r1 = resilient.route_query("What is POL-204?")
    assert r1.intent == "policy_qa"
    assert failovers == 1
    assert flaky.calls == 2

    # Second call sees open circuit -> skips flaky primary immediately
    r2 = resilient.route_query("What is POL-309?")
    assert r2.intent == "policy_qa"
    assert failovers == 2
    assert flaky.calls == 2


def test_workbench_ui_and_prometheus_metrics_endpoint(tmp_path: Path) -> None:
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )
    with TestClient(api) as client:
        ui_resp = client.get("/ui")
        assert ui_resp.status_code == 200
        assert "Underwriter Adjudication Workbench" in ui_resp.text

        client.post(
            "/v1/query",
            headers=CLAIMANT_HEADERS,
            json={"query": "What is the ICU room rent limit in POL-204?"},
        )
        metrics_resp = client.get("/metrics")
        assert metrics_resp.status_code == 200
        assert "veritas_requests_total" in metrics_resp.text
        assert "veritas_request_duration_seconds_count" in metrics_resp.text
