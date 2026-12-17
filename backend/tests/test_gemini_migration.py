import json
import time

import pytest

from app.core.config import settings
from app.core.database import DatabaseManager, DatabaseUnavailableError
from app.services.ai_service import (
    AIConfigurationError,
    AIProviderError,
    AIQuotaError,
    AIService,
    classify_gemini_error,
    redact_secrets,
)
from tests.conftest import create_sample_pdf_bytes, register_and_auth_header


def _configure_four_models(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaTestFakeSecretKey1234567890")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.8-flash")
    monkeypatch.setattr(
        settings,
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.5-flash-lite,gemini-3.7-flash,gemini-4-hydrogen",
    )
    monkeypatch.setattr(settings, "GEMINI_MAX_MODEL_ATTEMPTS", 4)
    monkeypatch.setattr(settings, "GEMINI_USE_INTERACTIONS", False)


def test_secret_redaction_and_error_classification(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaTestFakeSecretKey1234567890")
    redacted = redact_secrets("Request failed with key AIzaTestFakeSecretKey1234567890 and sk-abc1234567890123")
    assert "AIzaTestFakeSecretKey1234567890" not in redacted
    assert "sk-abc1234567890123" not in redacted

    assert classify_gemini_error(401, "API_KEY_INVALID")["category"] == "auth"
    assert classify_gemini_error(403, "PERMISSION_DENIED")["category"] == "permission"
    assert classify_gemini_error(429, "Rate limit exceeded for model gemini-4-hydrogen (limit: 20 requests per day)")["category"] == "quota_rpd"
    assert classify_gemini_error(429, "Rate limit exceeded per minute for model, retryDelay: 25s")["category"] == "rate_limit_rpm"
    assert classify_gemini_error(429, "Project-wide spending limit exceeded for billing account")["category"] == "quota_global"
    assert classify_gemini_error(404, "models/gemini-2.0-flash is no longer available")["category"] == "model_unavailable"
    assert classify_gemini_error(503, "This model is currently experiencing high demand")["category"] == "temporary"


def test_1_primary_model_succeeds(monkeypatch):
    svc = AIService()
    _configure_four_models(monkeypatch)
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        return "PRIMARY_OK"

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    out = svc.generate_text(system_prompt="test", user_prompt="hello")
    assert out == "PRIMARY_OK"
    assert calls == ["gemini-3.8-flash"]
    meta = svc.get_last_call_meta()
    assert meta["model_used"] == "gemini-3.8-flash"
    assert meta["is_fallback"] is False


def test_2_primary_model_specific_429_fallback_succeeds(monkeypatch):
    svc = AIService()
    _configure_four_models(monkeypatch)
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        if model == "gemini-3.8-flash":
            raise RuntimeError("429 Rate limit exceeded for model gemini-3.8-flash (requests per day)")
        return "FALLBACK_LITE_OK"

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    out = svc.generate_text(system_prompt="test", user_prompt="hello")
    assert out == "FALLBACK_LITE_OK"
    assert calls == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    meta = svc.get_last_call_meta()
    assert meta["model_used"] == "gemini-3.5-flash-lite"
    assert meta["is_fallback"] is True
    assert "Gemini 3.5 Flash Lite (automatic fallback)" in meta["notice"]


def test_3_primary_returns_404_fallback_succeeds(monkeypatch):
    svc = AIService()
    _configure_four_models(monkeypatch)
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        if model == "gemini-3.8-flash":
            raise RuntimeError("404 NOT_FOUND: model not found")
        return "FALLBACK_OK"

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    out = svc.generate_text(system_prompt="test", user_prompt="hello")
    assert out == "FALLBACK_OK"
    assert calls == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    assert svc.cooldown_manager.is_available("gemini-3.8-flash") is False


def test_4_all_model_specific_quotas_exhausted(monkeypatch):
    svc = AIService()
    _configure_four_models(monkeypatch)
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        raise RuntimeError(f"429 RESOURCE_EXHAUSTED: requests per day exhausted for {model}")

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    with pytest.raises(AIQuotaError):
        svc.generate_text(system_prompt="test", user_prompt="hello")
    assert calls == [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.7-flash",
        "gemini-4-hydrogen",
    ]


def test_5_global_spending_limit_does_not_fallback(monkeypatch):
    svc = AIService()
    _configure_four_models(monkeypatch)
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        raise RuntimeError("429 Project-wide spending limit exceeded on billing account")

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    with pytest.raises(AIQuotaError):
        svc.generate_text(system_prompt="test", user_prompt="hello")
    assert calls == ["gemini-3.8-flash"]


def test_6_invalid_api_key_stops_fallback(monkeypatch):
    svc = AIService()
    _configure_four_models(monkeypatch)
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        raise RuntimeError("401 API_KEY_INVALID")

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    with pytest.raises(AIConfigurationError):
        svc.generate_text(system_prompt="test", user_prompt="hello")
    assert calls == ["gemini-3.8-flash"]


def test_7_temporary_503_retries_then_falls_back(monkeypatch):
    svc = AIService()
    _configure_four_models(monkeypatch)
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    calls = []

    def fake_sdk(*, model, **_kwargs):
        calls.append(model)
        if model == "gemini-3.8-flash":
            raise RuntimeError("503 UNAVAILABLE: experiencing high demand")
        return "RECOVERED_ON_FALLBACK"

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk)
    out = svc.generate_text(system_prompt="test", user_prompt="hello")
    assert out == "RECOVERED_ON_FALLBACK"
    # Primary retried once (2 attempts), then failed over cleanly to fallback
    assert calls == ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]


def test_8_and_9_cooldown_skips_exhausted_model_and_recovers(monkeypatch):
    svc = AIService()
    _configure_four_models(monkeypatch)
    calls = []

    def fake_sdk_first(*, model, **_kwargs):
        calls.append(model)
        if model == "gemini-3.8-flash":
            raise RuntimeError("429 Rate limit exceeded for model (requests per day)")
        return f"OK_FROM_{model}"

    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", fake_sdk_first)
    # 1st call fails on 3.8-flash and falls back to 3.5-flash-lite
    assert svc.generate_text(system_prompt="test", user_prompt="1") == "OK_FROM_gemini-3.5-flash-lite"
    # 2nd call skips 3.8-flash completely while in cooldown (never wastes quota probing it)
    calls.clear()
    assert svc.generate_text(system_prompt="test", user_prompt="2") == "OK_FROM_gemini-3.5-flash-lite"
    assert calls == ["gemini-3.5-flash-lite"]

    # Simulate cooldown expiry -> 3.8-flash recovers automatically
    svc.cooldown_manager._states["gemini-3.8-flash"]["cooldown_until"] = time.time() - 5.0
    assert svc.cooldown_manager.is_available("gemini-3.8-flash") is True
    calls.clear()
    monkeypatch.setattr(svc, "_call_gemini_sdk_generate", lambda *, model, **_kw: calls.append(model) or f"RECOVERED_{model}")
    assert svc.generate_text(system_prompt="test", user_prompt="3") == "RECOVERED_gemini-3.8-flash"
    assert calls == ["gemini-3.8-flash"]


def test_10_all_ai_modules_use_centralized_failover(test_env, monkeypatch):
    client, _ = test_env
    headers, _ = register_and_auth_header(client, "Failover Tester", "failover@uni.edu")

    from app.services.ai_service import ai_service

    ai_service.cooldown_manager.reset()
    _configure_four_models(monkeypatch)

    proj = client.post(
        "/api/projects",
        json={"title": "Failover Project", "research_topic": "Plant Disease ML"},
        headers=headers,
    ).json()
    pid = proj["id"]

    pdf1 = create_sample_pdf_bytes("Paper A: Classical ML")
    pdf2 = create_sample_pdf_bytes("Paper B: Transfer CNN")
    up = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[
            ("files", ("a.pdf", pdf1, "application/pdf")),
            ("files", ("b.pdf", pdf2, "application/pdf")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    p1_id = up.json()["uploaded"][0]["id"]
    p2_id = up.json()["uploaded"][1]["id"]

    # Index for RAG
    assert client.post(f"/api/rag/index/{pid}", json={}, headers=headers).status_code == 200

    # Mock primary 429 RPD -> fallback 3.5-flash-lite succeeds across EVERY AI module
    def fake_sdk(*, model, system_prompt, **_kwargs):
        if model == "gemini-3.8-flash":
            raise RuntimeError("429 Rate limit exceeded for model (requests per day)")
        if "Summarize the provided paper" in system_prompt:
            return json.dumps(
                {
                    "research_title": "Paper A: Classical ML",
                    "research_objective": "Classify leaf diseases.",
                    "problem_statement": "Manual inspection is slow.",
                    "research_methodology": "SVM with GLCM.",
                    "dataset_used": "PlantVillage",
                    "algorithms_or_techniques": "SVM",
                    "important_results": "88% accuracy",
                    "performance_metrics": "Accuracy 88%",
                    "advantages": "Low compute",
                    "limitations": "Feature engineering",
                    "future_research_directions": "CNN transfer learning",
                    "conclusion": "SVM baseline works.",
                }
            )
        if "multi-paper comparative analysis" in system_prompt:
            return json.dumps(
                {
                    "comparison_table": [
                        {
                            "paper_id": p1_id,
                            "paper_title": "Paper A",
                            "research_objective": "Obj",
                            "problem_addressed": "Prob",
                            "methodology": "SVM",
                            "algorithms": "SVM",
                            "dataset": "PlantVillage",
                            "evaluation_metrics": "Acc",
                            "results": "88%",
                            "advantages": "Fast",
                            "limitations": "Handcrafted",
                            "research_contributions": "Baseline",
                        },
                        {
                            "paper_id": p2_id,
                            "paper_title": "Paper B",
                            "research_objective": "Obj",
                            "problem_addressed": "Prob",
                            "methodology": "CNN",
                            "algorithms": "ResNet50",
                            "dataset": "PlantVillage",
                            "evaluation_metrics": "Acc",
                            "results": "97%",
                            "advantages": "Accurate",
                            "limitations": "Heavy",
                            "research_contributions": "Transfer learning",
                        },
                    ],
                    "common_methodologies": ["PlantVillage evaluation"],
                    "different_approaches": ["SVM vs ResNet50"],
                    "common_findings": ["High accuracy on lab leaves"],
                    "conflicting_findings": ["Compute vs accuracy"],
                    "strong_and_weak_areas": {"strong_areas": ["Classification"], "weak_areas": ["Field noise"]},
                    "overall_comparative_analysis": "CNN outperforms SVM.",
                }
            )
        if "identifying evidence-based research gaps" in system_prompt:
            return json.dumps(
                {
                    "scope_disclaimer": "Based on the 2 analyzed papers.",
                    "common_research_limitations": ["Lab dataset bias"],
                    "unaddressed_research_problems": ["Field lighting"],
                    "dataset_limitations": ["PlantVillage"],
                    "methodological_limitations": ["Static splits"],
                    "performance_limitations": ["Heavy models"],
                    "unexplored_combinations": ["Lightweight XAI"],
                    "gaps": [
                        {
                            "gap_title": "Field Domain Adaptation",
                            "category": "explicit_author_limitation",
                            "detailed_explanation": "Field images degrade accuracy.",
                            "supporting_paper_references": ["Paper A", "Paper B"],
                            "evidence_from_papers": "Both note lab-only photos.",
                            "why_important": "Real farm use.",
                            "possible_research_direction": "Field augmentation.",
                            "suggested_research_question": "How to generalize to field photos?",
                        }
                    ],
                }
            )
        if "literature survey" in system_prompt:
            return json.dumps(
                {
                    "introduction": "Intro.",
                    "background": "Background.",
                    "review_of_existing_research": "Review.",
                    "paper_wise_contributions": [{"citation": "[1]", "title": "Paper A", "contribution": "SVM"}],
                    "comparison_of_methodologies": "Comparison.",
                    "comparative_findings": "Findings.",
                    "research_limitations": "Limitations.",
                    "identified_research_gaps": "Gaps.",
                    "future_research_directions": "Future.",
                    "conclusion": "Conclusion.",
                }
            )
        if "simulated" in system_prompt.lower() or "peer review" in system_prompt.lower():
            return json.dumps(
                {
                    "disclaimer": "Educational AI simulation.",
                    "overall_score": 80,
                    "criterion_scores": {
                        "originality_within_context": 78,
                        "problem_clarity": 82,
                        "literature_review_quality": 76,
                        "methodology": 81,
                        "technical_contribution": 80,
                        "experimental_evaluation": 79,
                        "result_interpretation": 80,
                        "writing_quality": 83,
                        "limitations_discussion": 77,
                    },
                    "strengths": ["Clear"],
                    "weaknesses": ["Small corpus"],
                    "missing_information": ["Ablations"],
                    "suggestions_for_improvement": ["Add field test"],
                    "detailed_reviewer_comments": "Good baseline.",
                    "recommendation": "Minor Revision",
                }
            )
        # RAG chat response
        return "Paper A uses SVM [Paper A: Classical ML, p. 1]."

    monkeypatch.setattr(ai_service, "_call_gemini_sdk_generate", fake_sdk)

    endpoints_and_bodies = [
        (f"/api/analysis/summarize/{p1_id}", None),
        (f"/api/analysis/compare/{pid}", {"paper_ids": [p1_id, p2_id]}),
        (f"/api/analysis/research-gaps/{pid}", {"paper_ids": [p1_id, p2_id]}),
        (f"/api/analysis/literature-survey/{pid}", {"paper_ids": [p1_id, p2_id], "citation_style": "IEEE"}),
        (f"/api/analysis/peer-review/{p1_id}", {"focus_notes": "Check baselines"}),
        ("/api/rag/chat", {"project_id": pid, "question": "Which algorithm is used?"}),
    ]

    for url, body in endpoints_and_bodies:
        resp = client.post(url, json=body, headers=headers) if body is not None else client.post(url, headers=headers)
        assert resp.status_code == 200, f"{url} failed: {resp.text}"
        meta = resp.json().get("ai_meta")
        assert meta is not None
        assert meta["model_used"] == "gemini-3.5-flash-lite"
        assert meta["is_fallback"] is True

    # Verify /api/settings/status reports active fallback model & cooldown
    st = client.get("/api/settings/status", headers=headers)
    assert st.status_code == 200
    g_status = st.json()["gemini_status"]
    assert g_status["primary_model"] == "gemini-3.8-flash"
    assert g_status["active_model"] == "gemini-3.5-flash-lite"
    assert g_status["any_model_in_cooldown"] is True
    assert g_status["verified_fallback_count"] >= 1


def test_configured_mongodb_uri_does_not_silently_fallback(monkeypatch):
    monkeypatch.setattr(settings, "MONGODB_URI", "mongodb+srv://user:pass@invalid-cluster.example.net/db")
    monkeypatch.setattr(settings, "ALLOW_LOCAL_DB_FALLBACK", True)

    from pymongo.errors import ServerSelectionTimeoutError

    class FailingClient:
        def __init__(self, *_args, **_kwargs):
            pass

        @property
        def admin(self):
            return self

        def command(self, _cmd):
            raise ServerSelectionTimeoutError("SSL handshake failed: TLSV1_ALERT_INTERNAL_ERROR")

    import app.core.database as db_mod

    monkeypatch.setattr(db_mod, "MongoClient", FailingClient)
    mgr = DatabaseManager()
    with pytest.raises(DatabaseUnavailableError):
        mgr.connect()
    assert mgr.is_mock is False
