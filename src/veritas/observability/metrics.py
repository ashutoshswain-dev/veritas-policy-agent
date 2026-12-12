from __future__ import annotations

import threading
from collections import defaultdict


class MetricsRegistry:
    """Thread-safe Prometheus-compatible metrics registry for Veritas API."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._hist_sum: dict[str, float] = defaultdict(float)
        self._hist_count: dict[str, int] = defaultdict(int)
        self._hist_buckets: dict[str, list[tuple[float, int]]] = {
            "veritas_request_duration_seconds": [
                (0.01, 0),
                (0.05, 0),
                (0.1, 0),
                (0.25, 0),
                (0.5, 0),
                (1.0, 0),
                (2.5, 0),
                (5.0, 0),
            ]
        }

    def inc(self, name: str, value: float = 1.0, **labels: str) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._counters[key] += value

    def observe_duration(
        self,
        seconds: float,
        name: str = "veritas_request_duration_seconds",
    ) -> None:
        with self._lock:
            self._hist_sum[name] += seconds
            self._hist_count[name] += 1
            buckets = self._hist_buckets.setdefault(
                name, [(0.05, 0), (0.25, 0), (1.0, 0), (5.0, 0)]
            )
            for idx, (bound, count) in enumerate(buckets):
                if seconds <= bound:
                    buckets[idx] = (bound, count + 1)

    @staticmethod
    def _fmt_labels(labels: tuple[tuple[str, str], ...]) -> str:
        if not labels:
            return ""
        inner = ",".join(f'{k}="{v}"' for k, v in labels)
        return f"{{{inner}}}"

    def render_prometheus(self) -> str:
        lines: list[str] = [
            "# HELP veritas_requests_total Total HTTP requests by endpoint and status.",
            "# TYPE veritas_requests_total counter",
            "# HELP veritas_hitl_escalations_total Total claims paused for human review.",
            "# TYPE veritas_hitl_escalations_total counter",
            "# HELP veritas_abstentions_total Total queries abstained due to missing evidence.",
            "# TYPE veritas_abstentions_total counter",
            "# HELP veritas_llm_failovers_total Total LLM errors using deterministic fallback.",
            "# TYPE veritas_llm_failovers_total counter",
        ]
        with self._lock:
            for (name, labels), val in sorted(self._counters.items()):
                lines.append(f"{name}{self._fmt_labels(labels)} {val}")

            for h_name, buckets in self._hist_buckets.items():
                lines.append(f"# HELP {h_name} Request latency histogram in seconds.")
                lines.append(f"# TYPE {h_name} histogram")
                for bound, count in buckets:
                    lines.append(f'{h_name}_bucket{{le="{bound}"}} {count}')
                lines.append(f'{h_name}_bucket{{le="+Inf"}} {self._hist_count[h_name]}')
                lines.append(f"{h_name}_sum {self._hist_sum[h_name]:.6f}")
                lines.append(f"{h_name}_count {self._hist_count[h_name]}")

        return "\n".join(lines) + "\n"
