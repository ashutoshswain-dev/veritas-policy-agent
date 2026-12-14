from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from veritas.agent.graph import build_policy_agent_graph
from veritas.agent.llm import (
    DeterministicRuleLLM,
    GeminiAgentLLM,
    format_prolonged_history,
)
from veritas.agent.resilience import ResilientAgentLLM
from veritas.agent.state import FinalAnswer, RelevanceGrade, RouteDecision
from veritas.api.app import create_app
from veritas.ingestion.models import PolicyChunk
from veritas.retrieval.embedder import DeterministicHashEmbedder
from veritas.retrieval.hybrid import HybridRetriever
from veritas.tools.db import PolicyDatabase


def _make_chunks() -> list[PolicyChunk]:
    chunks = [
        PolicyChunk(
            chunk_id=f"POL-880::{i:04d}",
            doc_id="POL-880",
            title="Apex Sovereign Master Policy",
            section_path=f"Section {i}",
            raw_text=f"Clause {i}: Apex Sovereign rule {i} with room rent 1.5% and ICU 3%.",
            text=f"POL-880 Section {i} Clause {i}: Apex Sovereign rule {i} room rent 1.5% ICU 3%.",
            category="health",
            word_count=12,
        )
        for i in range(1, 16)
    ]
    chunks.append(
        PolicyChunk(
            chunk_id="POL-204::0001",
            doc_id="POL-204",
            title="Veritas Health Shield",
            section_path="Section 1",
            raw_text="Veritas Health Shield base limit INR 5,00,000 and 1% room rent.",
            text="POL-204 Section 1 Veritas Health Shield base limit INR 5,00,000 1% room rent.",
            category="health",
            word_count=12,
        )
    )
    return chunks


def test_multiturn_coreference_and_cross_question_routing() -> None:
    llm = DeterministicRuleLLM()
    history = [
        {"role": "user", "content": "How does room rent proportionate deduction work in POL-880?"},
        {"role": "assistant", "content": "Under POL-880, room rent is capped at 1.5%."},
    ]

    for followup in (
        "Wait, why?",
        "Explain that simply",
        "What if it wasn't an accident?",
        "Break down the exact math",
        "Are you sure about that?",
    ):
        decision = llm.route_query(followup, history=history)
        assert decision.intent == "policy_qa"
        assert decision.policy_code == "POL-880"

    compare_decision = llm.route_query("Compare that exact scenario with POL-204", history=history)
    assert compare_decision.intent == "compare"
    assert set(compare_decision.policy_codes) == {"POL-204", "POL-880"}


def test_holistic_doc_context_loads_all_doc_chunks_when_enabled(tmp_path: Path) -> None:
    chunks = _make_chunks()
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())
    db = PolicyDatabase(tmp_path / "test.db")
    llm = DeterministicRuleLLM()

    holistic_graph = build_policy_agent_graph(
        retriever=retriever,
        db=db,
        llm=llm,
        holistic_doc_context=True,
    )
    res_holistic = holistic_graph.invoke(
        {"query": "Explain POL-880 room rent rule"},
        config={"configurable": {"thread_id": "t-holistic"}},
    )
    holistic_ids = [c.chunk_id for c in res_holistic["retrieved_chunks"]]
    assert len(holistic_ids) == 15
    assert all(cid.startswith("POL-880::") for cid in holistic_ids)

    standard_graph = build_policy_agent_graph(
        retriever=retriever,
        db=db,
        llm=llm,
    )
    res_standard = standard_graph.invoke(
        {"query": "Explain POL-880 room rent rule"},
        config={"configurable": {"thread_id": "t-standard"}},
    )
    assert len(res_standard["retrieved_chunks"]) == 8


def test_gemini_synthesis_prompt_includes_history_and_plain_english_guide(
    monkeypatch,
) -> None:
    captured_prompts: list[str] = []

    class _FakeModels:
        def generate_content(self, model: str, contents: str, config=None):
            captured_prompts.append(contents)
            return SimpleNamespace(
                text=FinalAnswer(
                    answer="Plain English explanation [POL-880::0001].",
                    citations=[],
                    abstained=False,
                ).model_dump_json()
            )

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = _FakeModels()

    import google.genai as genai

    monkeypatch.setattr(genai, "Client", _FakeClient)
    gemini = GeminiAgentLLM(api_key="test-key")
    resilient = ResilientAgentLLM(
        primary=gemini, fallback=DeterministicRuleLLM(), base_backoff_s=0.0
    )

    history = [
        {"role": "user", "content": "How does POL-880 room rent work?"},
        {"role": "assistant", "content": "It has a 1.5% cap."},
    ]
    ans = resilient.synthesize_answer(
        query="Explain that in super simple words",
        chunks=[_make_chunks()[0]],
        payout=None,
        history=history,
    )
    assert "Plain English explanation" in ans.answer
    assert len(captured_prompts) == 1
    prompt = captured_prompts[0]
    assert "How does POL-880 room rent work?" in prompt
    assert "Explain that in super simple words" in prompt
    assert "hidden traps" in prompt.lower()
    assert "proportionate deduction" in prompt.lower()


def test_gemini_general_chat_routing_and_graph_node(monkeypatch, tmp_path: Path) -> None:
    class _FakeModels:
        def generate_content(self, model: str, contents: str, config=None):
            if "compliance router" in contents:
                return SimpleNamespace(
                    text=RouteDecision(intent="general_chat").model_dump_json()
                )
            return SimpleNamespace(
                text=FinalAnswer(
                    answer="Hi! A deductible is what you pay first, while coinsurance is a split.",
                    citations=[],
                    abstained=False,
                    suggested_followups=[
                        "Check POL-204 deductible",
                        "Compare POL-204 and POL-309",
                    ],
                ).model_dump_json()
            )

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = _FakeModels()

    import google.genai as genai

    monkeypatch.setattr(genai, "Client", _FakeClient)
    gemini = GeminiAgentLLM(api_key="test-key")
    decision = gemini.route_query("Explain deductible vs coinsurance in simple terms")
    assert decision.intent == "general_chat"

    chunks = _make_chunks()
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())
    db = PolicyDatabase(tmp_path / "chat.db")
    graph = build_policy_agent_graph(retriever=retriever, db=db, llm=gemini)

    result = graph.invoke(
        {"query": "Explain deductible vs coinsurance in simple terms"},
        config={"configurable": {"thread_id": "t-general-chat"}},
    )
    assert result["trace"] == ["router", "general_chat"]
    assert result["final_answer"].abstained is False
    assert len(result["final_answer"].suggested_followups) == 2


def test_suggested_followups_serialized_in_query_and_stream(
    monkeypatch, tmp_path: Path
) -> None:
    class _FakeModels:
        def generate_content(self, model: str, contents: str, config=None):
            if "compliance router" in contents:
                return SimpleNamespace(
                    text=RouteDecision(intent="general_chat").model_dump_json()
                )
            return SimpleNamespace(
                text=FinalAnswer(
                    answer="Hello! I am Veritas, your AI insurance assistant.",
                    citations=[],
                    abstained=False,
                    suggested_followups=["What is covered in POL-204?"],
                ).model_dump_json()
            )

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = _FakeModels()

    import google.genai as genai

    monkeypatch.setattr(genai, "Client", _FakeClient)
    gemini = GeminiAgentLLM(api_key="test-key")
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        embedder=DeterministicHashEmbedder(),
        llm=gemini,
    )
    headers = {"X-API-Key": "clk_claimant_demo_key"}
    with TestClient(api) as client:
        resp = client.post("/v1/query", headers=headers, json={"query": "Hey! Who are you?"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["final_answer"]["suggested_followups"] == ["What is covered in POL-204?"]

        stream_resp = client.post(
            "/v1/query/stream", headers=headers, json={"query": "Hey! Who are you?"}
        )
        assert stream_resp.status_code == 200
        assert "What is covered in POL-204?" in stream_resp.text


def test_prolonged_history_compaction_and_cross_thread_recall(
    monkeypatch, tmp_path: Path
) -> None:
    long_history = [
        {
            "role": "user" if i % 2 == 0 else "assistant",
            "content": (
                f"Turn {i}: Checking POL-880 for MEM-1001."
                if i == 0
                else f"Turn {i}: Follow-up detail #{i} on room rent."
            ),
        }
        for i in range(24)
    ]
    formatted = format_prolonged_history(long_history, recent_window=10, summarize_threshold=8)
    assert "Rolling summary of earlier turns (14 messages):" in formatted
    assert "POL-880" in formatted
    assert "MEM-1001" in formatted
    assert "Turn 23: Follow-up detail #23 on room rent." in formatted

    captured_router_prompts: list[str] = []

    class _FakeModels:
        def generate_content(self, model: str, contents: str, config=None):
            if "compliance router" in contents:
                captured_router_prompts.append(contents)
                return SimpleNamespace(
                    text=RouteDecision(
                        intent="compare",
                        policy_code="POL-204",
                        policy_codes=["POL-204", "POL-309"],
                    ).model_dump_json()
                )
            if "Evaluate whether" in contents:
                return SimpleNamespace(
                    text=RelevanceGrade(is_relevant=True, reasoning="ok").model_dump_json()
                )
            if "Rewrite the user's" in contents:
                return SimpleNamespace(text="Compare POL-204 and POL-309")
            return SimpleNamespace(
                text=FinalAnswer(
                    answer="Cross-thread comparison [POL-204::0001] [POL-309::0001].",
                    citations=[],
                    abstained=False,
                    suggested_followups=["Check POL-309 delay limit"],
                ).model_dump_json()
            )

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = _FakeModels()

    import google.genai as genai

    monkeypatch.setattr(genai, "Client", _FakeClient)
    gemini = GeminiAgentLLM(api_key="test-key")
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        embedder=DeterministicHashEmbedder(),
        llm=gemini,
    )
    headers = {"X-API-Key": "clk_claimant_demo_key"}
    with TestClient(api) as client:
        r1 = client.post(
            "/v1/query",
            headers=headers,
            json={"query": "Check POL-204 for a 66-year-old", "thread_id": "thr-first"},
        )
        assert r1.status_code == 200

        r2 = client.post(
            "/v1/query",
            headers=headers,
            json={
                "query": "In our previous thread we checked POL-204—compare with POL-309",
                "thread_id": "thr-second",
            },
        )
        assert r2.status_code == 200
        assert any("thr-first" in p for p in captured_router_prompts)


def test_turn_anchored_memory_pins_backref_and_explicit_quoted_turn(
    monkeypatch, tmp_path: Path
) -> None:
    history: list[dict[str, str]] = []
    for t in range(1, 13):
        history.append({"role": "user", "content": f"Question {t} about POL-204."})
        if t == 2:
            history.append(
                {
                    "role": "assistant",
                    "content": (
                        "Turn 2 exact calculation: payable amount is INR 42,500 [POL-204::0001]."
                    ),
                }
            )
        else:
            history.append(
                {"role": "assistant", "content": f"Answer {t} about standard room rent."}
            )

    anchored = format_prolonged_history(
        history,
        recent_window=10,
        summarize_threshold=8,
        current_query="As you said earlier about INR 42,500—what if the stay was 5 days?",
    )
    assert "PINNED REFERENCED TURN(S):" in anchored
    assert "[Turn 2] assistant: Turn 2 exact calculation: payable amount is INR 42,500" in anchored
    assert "[Turn 12] assistant:" in anchored

    captured_synth_prompts: list[str] = []

    class _FakeModels:
        def generate_content(self, model: str, contents: str, config=None):
            if "compliance router" in contents:
                return SimpleNamespace(
                    text=RouteDecision(intent="policy_qa", policy_code="POL-204").model_dump_json()
                )
            if "Evaluate whether" in contents:
                return SimpleNamespace(
                    text=RelevanceGrade(is_relevant=True, reasoning="ok").model_dump_json()
                )
            if "Rewrite the user's" in contents:
                return SimpleNamespace(text="POL-204 room rent calculation")
            captured_synth_prompts.append(contents)
            return SimpleNamespace(
                text=FinalAnswer(
                    answer="Based on Turn 1, here is the updated breakdown [POL-204::0001].",
                    citations=[],
                    abstained=False,
                ).model_dump_json()
            )

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = _FakeModels()

    import google.genai as genai

    monkeypatch.setattr(genai, "Client", _FakeClient)
    gemini = GeminiAgentLLM(api_key="test-key")
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        embedder=DeterministicHashEmbedder(),
        llm=gemini,
    )
    headers = {"X-API-Key": "clk_claimant_demo_key"}
    with TestClient(api) as client:
        r1 = client.post(
            "/v1/query",
            headers=headers,
            json={"query": "What is POL-204 room rent limit?", "thread_id": "thr-quote"},
        )
        assert r1.status_code == 200

        r2 = client.post(
            "/v1/query",
            headers=headers,
            json={
                "query": "What if it's an ICU stay?",
                "thread_id": "thr-quote",
                "quoted_turn": {"turn_index": 1, "excerpt": "Based on Turn 1"},
            },
        )
        assert r2.status_code == 200

        r3 = client.post(
            "/v1/query/stream",
            headers=headers,
            json={
                "query": "Break down the ICU limit",
                "thread_id": "thr-quote",
                "quoted_turn": {"turn_index": 1, "excerpt": "Based on Turn 1"},
            },
        )
        assert r3.status_code == 200
        assert any("PINNED REFERENCED TURN(S):" in p for p in captured_synth_prompts)


def test_typo_tolerance_hybrid_retriever_and_router_normalization(monkeypatch) -> None:
    chunks = [
        PolicyChunk(
            chunk_id="POL-204::0001",
            doc_id="POL-204",
            title="Veritas Health Shield",
            section_path="Section 1",
            raw_text="Standard room rent cap 1% and proportionate deduction applies.",
            text="POL-204 Section 1 Standard room rent cap 1% proportionate deduction.",
            category="health",
            word_count=10,
        ),
        PolicyChunk(
            chunk_id="POL-204::0004",
            doc_id="POL-204",
            title="Veritas Health Shield",
            section_path="Section 4",
            raw_text="Pre-existing disease (PED) has a 24-month waiting period.",
            text="POL-204 Section 4 Pre-existing disease waiting period 24 months.",
            category="health",
            word_count=10,
        ),
    ]
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())
    ped_hits = retriever.search("wating perod pre exsting desease", top_k=1)
    assert ped_hits[0].chunk.chunk_id == "POL-204::0004"

    prop_hits = retriever.search("proportionat deducton", top_k=1)
    assert prop_hits[0].chunk.chunk_id == "POL-204::0001"

    rule_llm = DeterministicRuleLLM()
    d_qa = rule_llm.route_query("in pol 204 wht is the wating perod for pre exsting desease?")
    assert d_qa.intent == "policy_qa"
    assert d_qa.policy_code == "POL-204"

    d_claim = rule_llm.route_query("adjudicat hosptl cliam for mem1001 amount inr 50000")
    assert d_claim.intent == "claim_adjudication"
    assert d_claim.member_id == "MEM-1001"

    captured_prompts: list[str] = []

    class _FakeModels:
        def generate_content(self, model: str, contents: str, config=None):
            captured_prompts.append(contents)
            if "compliance router" in contents:
                return SimpleNamespace(
                    text=RouteDecision(intent="policy_qa", policy_code="POL-204").model_dump_json()
                )
            return SimpleNamespace(text="POL-204 waiting period for pre-existing disease")

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = _FakeModels()

    import google.genai as genai

    monkeypatch.setattr(genai, "Client", _FakeClient)
    gemini = GeminiAgentLLM(api_key="test-key")
    gemini.route_query("wht is wating perod in pol 204")
    gemini.rewrite_followup_query(
        "wat about emergncy accidnt",
        history=[{"role": "user", "content": "in pol 204"}],
    )
    assert any("TYPO & SHORTHAND NORMALIZATION" in p for p in captured_prompts)
    assert any("Silently normalize any spelling mistakes" in p for p in captured_prompts)
