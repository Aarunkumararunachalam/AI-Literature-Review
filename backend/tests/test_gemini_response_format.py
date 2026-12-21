"""Regression tests for Gemini API version pinning, structured JSON output, and 400 error classification."""

import json
import logging
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import settings
from app.models.schemas import PaperSummaryContent
from app.services.ai_service import (
    GEMINI_GENERATE_CONTENT_API_VERSION,
    GEMINI_INTERACTIONS_API_VERSION,
    GEMINI_INTERACTIONS_ENDPOINT,
    AIProviderError,
    AIService,
    classify_gemini_error,
)
from app.services.analysis_service import (
    ComparisonResult,
    LiteratureSurveySections,
    PeerReviewResult,
    ResearchGapsResult,
    analysis_service,
)
from tests.conftest import create_sample_pdf_bytes, register_and_auth_header


class _TinySchema(BaseModel):
    status: str
    count: int


def _configure_models(monkeypatch, use_interactions: bool = True):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaTestFakeSecretKey9876543210")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.8-flash")
    monkeypatch.setattr(
        settings,
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.5-flash-lite,gemini-4-hydrogen",
    )
    monkeypatch.setattr(settings, "GEMINI_MAX_MODEL_ATTEMPTS", 4)
    monkeypatch.setattr(settings, "GEMINI_USE_INTERACTIONS", use_interactions)


def test_1_structured_json_generate_content_config():
    from google.genai import types

    svc = AIService()
    cfg = svc._build_generate_content_config(
        types,
        system_prompt="Return JSON.",
        temperature=0.1,
        json_mode=True,
        response_schema=ResearchGapsResult,
    )
    assert cfg.response_mime_type == "application/json"
    assert cfg.response_schema is ResearchGapsResult
    assert cfg.max_output_tokens == settings.GEMINI_MAX_OUTPUT_TOKENS

    plain_cfg = svc._build_generate_content_config(
        types,
        system_prompt="Answer clearly.",
        temperature=0.2,
        json_mode=False,
        response_schema=None,
    )
    assert plain_cfg.response_mime_type is None
    assert plain_cfg.response_schema is None


def test_2_generate_content_client_pins_v1beta_even_with_env_override(monkeypatch):
    _configure_models(monkeypatch, use_interactions=False)
    monkeypatch.setenv("GOOGLE_GENAI_API_VERSION", "v1")

    captured = {}

    class FakeGenAIClient:
        def __init__(self, *, api_key, http_options):
            captured["api_key"] = api_key
            captured["http_options"] = http_options
            self._http_options = http_options

    import google.genai as genai_mod

    monkeypatch.setattr(genai_mod, "Client", FakeGenAIClient)

    svc = AIService()
    client, _types = svc._create_generate_content_client()
    assert client is not None
    assert captured["http_options"].api_version == "v1beta"
    assert GEMINI_GENERATE_CONTENT_API_VERSION == "v1beta"
    assert captured["http_options"].timeout >= 10000


def test_3_interactions_payload_excludes_generate_content_fields(monkeypatch):
    _configure_models(monkeypatch, use_interactions=True)
    svc = AIService()

    payload_with_schema = svc._build_interactions_payload(
        model="gemini-3.8-flash",
        system_prompt="Analyze.",
        user_prompt="Prompt.",
        temperature=0.15,
        json_mode=True,
        response_schema=ResearchGapsResult,
    )
    assert "response_mime_type" not in payload_with_schema
    assert "response_schema" not in payload_with_schema
    assert "response_json_schema" not in payload_with_schema
    assert payload_with_schema["response_format"]["type"] == "text"
    assert payload_with_schema["response_format"]["mime_type"] == "application/json"
    assert payload_with_schema["response_format"]["schema"] == ResearchGapsResult.model_json_schema()
    assert payload_with_schema["store"] is False

    payload_json_only = svc._build_interactions_payload(
        model="gemini-3.8-flash",
        system_prompt="Analyze.",
        user_prompt="Prompt.",
        temperature=0.15,
        json_mode=True,
        response_schema=None,
    )
    assert "response_mime_type" not in payload_json_only
    assert payload_json_only["response_format"] == {"type": "text", "mime_type": "application/json"}

    payload_text = svc._build_interactions_payload(
        model="gemini-3.8-flash",
        system_prompt="Chat.",
        user_prompt="Question.",
        temperature=0.15,
        json_mode=False,
        response_schema=None,
    )
    assert "response_mime_type" not in payload_text
    assert "response_format" not in payload_text
    assert GEMINI_INTERACTIONS_API_VERSION == "v1beta"
    assert GEMINI_INTERACTIONS_ENDPOINT == "https://generativelanguage.googleapis.com/v1beta/interactions"


def test_4_sdk_fallback_uses_v1beta_generate_content_not_interactions(monkeypatch):
    _configure_models(monkeypatch, use_interactions=True)
    monkeypatch.setenv("GOOGLE_GENAI_API_VERSION", "v1")

    captured = {"interactions_called": False, "generate_content_called": False}

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            captured["generate_content_called"] = True
            captured["model"] = model
            captured["contents"] = contents
            captured["config"] = config
            return SimpleNamespace(
                parsed=_TinySchema(status="ok", count=2),
                candidates=[],
                text='{"status":"ok","count":2}',
            )

    class FakeInteractions:
        def create(self, **_kwargs):
            captured["interactions_called"] = True
            raise AssertionError("SDK fallback must not re-enter client.interactions.create")

    class FakeGenAIClient:
        def __init__(self, *, api_key, http_options):
            captured["api_version"] = http_options.api_version
            self.models = FakeModels()
            self.interactions = FakeInteractions()

    import google.genai as genai_mod

    monkeypatch.setattr(genai_mod, "Client", FakeGenAIClient)

    svc = AIService()
    # Force REST interactions to hit a temporary 503 so _call_gemini falls back to sdk_generate_content
    monkeypatch.setattr(
        svc,
        "_call_gemini_interactions_rest",
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("503 UNAVAILABLE: overloaded")),
    )
    result = svc.generate_structured(
        system_prompt="Return tiny schema.",
        user_prompt="Hello.",
        schema_model=_TinySchema,
        feature="tiny_smoke",
    )
    assert result == {"status": "ok", "count": 2}
    assert captured["interactions_called"] is False
    assert captured["generate_content_called"] is True
    assert captured["api_version"] == "v1beta"
    assert captured["config"].response_mime_type == "application/json"
    assert captured["config"].response_schema is _TinySchema
    meta = svc.get_last_call_meta()
    assert meta["method"] == "sdk_generate_content"
    assert meta["api_version"] == "v1beta"


def test_5_api_version_mismatch_400_does_not_fallback_or_leak(monkeypatch, caplog):
    _configure_models(monkeypatch, use_interactions=False)
    svc = AIService()
    calls = []
    secret_prompt = "CONFIDENTIAL_PAPER_ABSTRACT_TOKEN_XYZ"
    api_version_error = (
        "400 INVALID_ARGUMENT: The field 'response_mime_type' is only available in v1beta. "
        "Change your version to v1beta to use this. key=AIzaTestFakeSecretKey9876543210"
    )

    info = classify_gemini_error(400, api_version_error)
    assert info["category"] == "request_config_error"
    assert "AIzaTestFakeSecretKey9876543210" not in info["message"]

    # Also verify non-version 400 payload mismatch mentioning unknown name is request_config_error
    info2 = classify_gemini_error(
        400,
        "400 INVALID_ARGUMENT: Unknown name 'response_mime_type': Cannot find field.",
    )
    assert info2["category"] == "request_config_error"

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        raise RuntimeError(api_version_error)

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    with caplog.at_level(logging.WARNING):
        with pytest.raises(AIProviderError) as exc_info:
            svc.generate_structured(
                system_prompt="Identify gaps.",
                user_prompt=secret_prompt,
                schema_model=ResearchGapsResult,
                feature="research_gaps",
            )

    # Must NOT fall back to any of the other 3 models
    assert calls == ["gemini-3.8-flash"]
    # Must NOT mark the model unavailable or put it in cooldown
    assert svc.cooldown_manager.is_available("gemini-3.8-flash") is True
    # Must include safe internal diagnostics
    err_msg = str(exc_info.value)
    assert "method=sdk_generate_content" in err_msg
    assert "api_version=v1beta" in err_msg
    assert "feature=research_gaps" in err_msg
    assert "model=gemini-3.8-flash" in err_msg
    assert "AIzaTestFakeSecretKey9876543210" not in err_msg
    assert secret_prompt not in err_msg

    log_text = "\n".join(r.message for r in caplog.records)
    assert "feature=research_gaps" in log_text
    assert "model=gemini-3.8-flash" in log_text
    assert "method=sdk_generate_content" in log_text
    assert "api_version=v1beta" in log_text
    assert "category=request_config_error" in log_text
    assert "AIzaTestFakeSecretKey9876543210" not in log_text
    assert secret_prompt not in log_text


def test_5b_interactions_400_version_mismatch_stops_immediately(monkeypatch):
    _configure_models(monkeypatch, use_interactions=True)
    svc = AIService()
    sdk_called = False
    rest_calls = []

    def fake_rest(*, model, **_kwargs):
        rest_calls.append(model)
        request = httpx.Request("POST", GEMINI_INTERACTIONS_ENDPOINT)
        response = httpx.Response(
            400,
            text='{"error":{"code":400,"status":"INVALID_ARGUMENT","message":"Unknown name \'response_mime_type\': Cannot find field."}}',
            request=request,
        )
        raise httpx.HTTPStatusError("HTTP 400", request=request, response=response)

    def fake_sdk(**_kwargs):
        nonlocal sdk_called
        sdk_called = True
        return "{}"

    monkeypatch.setattr(svc, "_call_gemini_interactions_rest", fake_rest)
    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)

    with pytest.raises(AIProviderError) as exc_info:
        svc.generate_structured(
            system_prompt="Identify gaps.",
            user_prompt="text",
            schema_model=ResearchGapsResult,
            feature="research_gaps",
        )

    assert rest_calls == ["gemini-3.8-flash"]
    assert sdk_called is False
    assert "method=rest_interactions" in str(exc_info.value)
    assert "api_version=v1beta" in str(exc_info.value)


def test_extract_json_handles_fenced_malformed_and_truncated():
    svc = AIService()
    assert svc._extract_json('```json\n{"status": "ok", "count": 1}\n```') == {"status": "ok", "count": 1}

    with pytest.raises(AIProviderError, match="empty"):
        svc._extract_json("   ")

    with pytest.raises(AIProviderError, match="truncated|incomplete"):
        svc._extract_json('{"status": "ok", "count": 1')

    with pytest.raises(AIProviderError, match="malformed|incomplete"):
        svc._extract_json('{"status": "ok", "count": }')

    with pytest.raises(AIProviderError, match="JSON object"):
        svc._extract_json('["not", "an", "object"]')


def test_6_to_10_all_ai_features_structured_schemas_and_rag(test_env, monkeypatch):
    client, _ = test_env
    headers, _ = register_and_auth_header(client, "Regression Tester", "regression@uni.edu")

    from app.services.ai_service import ai_service

    ai_service.cooldown_manager.reset()
    _configure_models(monkeypatch, use_interactions=True)

    proj = client.post(
        "/api/projects",
        json={"title": "Structured Output Audit", "research_topic": "ScholarForge"},
        headers=headers,
    ).json()
    pid = proj["id"]

    pdf1 = create_sample_pdf_bytes("Paper Alpha: Transformer Survey")
    pdf2 = create_sample_pdf_bytes("Paper Beta: Sparse Attention")
    up = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[
            ("files", ("alpha.pdf", pdf1, "application/pdf")),
            ("files", ("beta.pdf", pdf2, "application/pdf")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    p1_id = up.json()["uploaded"][0]["id"]
    p2_id = up.json()["uploaded"][1]["id"]
    assert client.post(f"/api/rag/index/{pid}", json={}, headers=headers).status_code == 200

    recorded = []

    class FakeResponse:
        status_code = 200

        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    class FakeHTTPClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, url, headers=None, json=None):
            recorded.append({"url": url, "body": json, "feature": ai_service._current_feature()})
            assert url == GEMINI_INTERACTIONS_ENDPOINT
            assert "response_mime_type" not in json
            assert "response_schema" not in json

            feat = ai_service._current_feature()
            if feat == "summarize_paper":
                assert json["response_format"]["mime_type"] == "application/json"
                out = {
                    "research_title": "Paper Alpha",
                    "research_objective": "Survey transformers.",
                    "problem_statement": "Quadratic attention cost.",
                    "research_methodology": "Comparative literature survey.",
                    "dataset_used": "Not reported in the provided document.",
                    "algorithms_or_techniques": "Multi-head self-attention",
                    "important_results": "Summarized 50 architectures.",
                    "performance_metrics": "Not reported in the provided document.",
                    "advantages": "Broad coverage.",
                    "limitations": "No empirical benchmarks.",
                    "future_research_directions": "Linear attention.",
                    "conclusion": "Transformers dominate NLP.",
                }
                return FakeResponse({"output_text": f"```json\n{json_dumps(out)}\n```"})
            if feat == "compare_papers":
                assert json["response_format"]["schema"] == ComparisonResult.model_json_schema()
                out = {
                    "comparison_table": [
                        {
                            "paper_id": p1_id,
                            "paper_title": "Paper Alpha",
                            "research_objective": "Survey",
                            "problem_addressed": "Complexity",
                            "methodology": "Survey",
                            "algorithms": "Attention",
                            "dataset": "N/A",
                            "evaluation_metrics": "N/A",
                            "results": "Taxonomy",
                            "advantages": "Comprehensive",
                            "limitations": "Qualitative",
                            "research_contributions": "Taxonomy",
                        },
                        {
                            "paper_id": p2_id,
                            "paper_title": "Paper Beta",
                            "research_objective": "Efficiency",
                            "problem_addressed": "Memory",
                            "methodology": "Sparse patterns",
                            "algorithms": "Sparse attention",
                            "dataset": "WikiText",
                            "evaluation_metrics": "Perplexity",
                            "results": "Lower memory",
                            "advantages": "Fast",
                            "limitations": "Approximation",
                            "research_contributions": "Sparse kernel",
                        },
                    ],
                    "common_methodologies": ["Self-attention"],
                    "different_approaches": ["Survey vs empirical"],
                    "common_findings": ["Attention scales quadratically"],
                    "conflicting_findings": ["None reported"],
                    "strong_and_weak_areas": {"strong_areas": ["Theory"], "weak_areas": ["Benchmarks"]},
                    "overall_comparative_analysis": "Sparse methods address quadratic bottlenecks.",
                }
                return FakeResponse({"output_text": json_dumps(out)})
            if feat == "research_gaps":
                assert json["response_format"]["schema"] == ResearchGapsResult.model_json_schema()
                out = {
                    "scope_disclaimer": "Scoped strictly to the 2 uploaded papers.",
                    "common_research_limitations": ["Limited benchmarks"],
                    "unaddressed_research_problems": ["Cross-modal long context"],
                    "dataset_limitations": ["Text-only"],
                    "methodological_limitations": ["No unified metric"],
                    "performance_limitations": ["Approximation error"],
                    "unexplored_combinations": ["Hybrid sparse-linear attention"],
                    "gaps": [
                        {
                            "gap_title": "Unified Long-Context Benchmarks",
                            "category": "ai_inferred_opportunity",
                            "detailed_explanation": "No shared benchmark compares both approaches.",
                            "supporting_paper_references": ["Paper Alpha", "Paper Beta"],
                            "evidence_from_papers": "Paper Alpha lacks benchmarks; Paper Beta tests only WikiText.",
                            "why_important": "Fair comparison is essential.",
                            "possible_research_direction": "Standardized long-sequence evaluation.",
                            "suggested_research_question": "How do sparse kernels perform across unified tasks?",
                        }
                    ],
                }
                return FakeResponse({"output_text": json_dumps(out)})
            if feat == "literature_survey":
                assert json["response_format"]["schema"] == LiteratureSurveySections.model_json_schema()
                out = {
                    "introduction": "Intro.",
                    "background": "Background.",
                    "review_of_existing_research": "Review.",
                    "paper_wise_contributions": [
                        {"citation": "[1]", "title": "Paper Alpha", "contribution": "Survey"}
                    ],
                    "comparison_of_methodologies": "Comparison.",
                    "comparative_findings": "Findings.",
                    "research_limitations": "Limitations.",
                    "identified_research_gaps": "Gaps.",
                    "future_research_directions": "Future.",
                    "conclusion": "Conclusion.",
                }
                return FakeResponse({"output_text": json_dumps(out)})
            if feat == "peer_review":
                assert json["response_format"]["schema"] == PeerReviewResult.model_json_schema()
                out = {
                    "disclaimer": "Educational AI simulation.",
                    "overall_score": 84,
                    "criterion_scores": {
                        "originality_within_context": 80,
                        "problem_clarity": 88,
                        "literature_review_quality": 85,
                        "methodology": 82,
                        "technical_contribution": 84,
                        "experimental_evaluation": 80,
                        "result_interpretation": 84,
                        "writing_quality": 86,
                        "limitations_discussion": 82,
                    },
                    "strengths": ["Clear taxonomy"],
                    "weaknesses": ["No ablations"],
                    "missing_information": ["Latency figures"],
                    "suggestions_for_improvement": ["Add runtime tests"],
                    "detailed_reviewer_comments": "Well written.",
                    "recommendation": "Minor Revision",
                }
                return FakeResponse({"output_text": json_dumps(out)})
            assert feat == "rag_chat"
            assert "response_format" not in json
            return FakeResponse({"output_text": "Paper Alpha surveys transformers [Paper Alpha: Transformer Survey, p. 1]."})

    json_dumps = json.dumps
    monkeypatch.setattr(httpx, "Client", FakeHTTPClient)

    # 6. Summarization
    r_sum = client.post(f"/api/analysis/summarize/{p1_id}", headers=headers)
    assert r_sum.status_code == 200
    PaperSummaryContent.model_validate(r_sum.json()["summary_content"])

    # 7. Comparison
    r_cmp = client.post(f"/api/analysis/compare/{pid}", json={"paper_ids": [p1_id, p2_id]}, headers=headers)
    assert r_cmp.status_code == 200
    ComparisonResult.model_validate(r_cmp.json()["comparison_content"])

    # 8. Research gaps
    r_gap = client.post(f"/api/analysis/research-gaps/{pid}", json={"paper_ids": [p1_id, p2_id]}, headers=headers)
    assert r_gap.status_code == 200
    ResearchGapsResult.model_validate(r_gap.json()["gap_analysis"])

    # 9. Literature survey (preserves formatted references)
    r_surv = client.post(
        f"/api/analysis/literature-survey/{pid}",
        json={"paper_ids": [p1_id, p2_id], "citation_style": "IEEE"},
        headers=headers,
    )
    assert r_surv.status_code == 200
    surv_body = r_surv.json()["content"]
    assert len(surv_body["references"]) == 2
    LiteratureSurveySections.model_validate({k: v for k, v in surv_body.items() if k != "references"})

    # 10. Peer review & RAG chat
    r_pr = client.post(f"/api/analysis/peer-review/{p1_id}", json={"focus_notes": "Check clarity"}, headers=headers)
    assert r_pr.status_code == 200
    PeerReviewResult.model_validate(r_pr.json()["review_content"])

    r_rag = client.post("/api/rag/chat", json={"project_id": pid, "question": "What does Paper Alpha cover?"}, headers=headers)
    assert r_rag.status_code == 200
    assert "Paper Alpha" in r_rag.json()["answer"]

    assert [item["feature"] for item in recorded] == [
        "summarize_paper",
        "compare_papers",
        "research_gaps",
        "literature_survey",
        "peer_review",
        "rag_chat",
    ]
