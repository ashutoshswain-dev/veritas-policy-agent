from __future__ import annotations

import argparse
import concurrent.futures
import math
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from veritas.agent.llm import DeterministicRuleLLM
from veritas.api.app import create_app
from veritas.retrieval.embedder import DeterministicHashEmbedder


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run concurrent load test against Veritas API.")
    parser.add_argument("--requests", type=int, default=120)
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmpdir:
        api = create_app(
            policies_dir=Path("data/policies"),
            db_path=Path(tmpdir) / "claims.db",
            checkpoint_db_path=Path(tmpdir) / "checkpoints.db",
            embedder=DeterministicHashEmbedder(),
            llm=DeterministicRuleLLM(),
        )
        headers = {"X-API-Key": "clk_claimant_demo_key"}
        payload = {"query": "What is the ICU room rent limit in POL-204?"}

        latencies_ms: list[float] = []
        ok_count = 0
        err_count = 0

        with TestClient(api) as client:

            def _one_call(_i: int) -> tuple[bool, float]:
                t0 = time.perf_counter()
                resp = client.post("/v1/query", headers=headers, json=payload)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                return resp.status_code == 200, dt_ms

            wall_start = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                for success, dt_ms in pool.map(_one_call, range(args.requests)):
                    latencies_ms.append(dt_ms)
                    if success:
                        ok_count += 1
                    else:
                        err_count += 1
            wall_elapsed = max(1e-6, time.perf_counter() - wall_start)

        rps = round(args.requests / wall_elapsed, 2)
        print("=== VERITAS CONCURRENT LOAD TEST ===")
        print(f"Requests / Concurrency : {args.requests} / {args.concurrency}")
        print(f"Succeeded / Failed     : {ok_count} / {err_count}")
        print(f"Throughput             : {rps} req/s")
        print(
            f"Latency p50 / p95 / p99: {_percentile(latencies_ms, 50)} ms / "
            f"{_percentile(latencies_ms, 95)} ms / {_percentile(latencies_ms, 99)} ms"
        )
        return 1 if err_count > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
