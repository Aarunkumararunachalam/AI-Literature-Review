"""Diagnostic script to validate all configured Gemini candidates and report safe model status."""

import sys
from pathlib import Path

import httpx
from google import genai
from google.genai import types

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings  # noqa: E402
from app.services.ai_service import (  # noqa: E402
    GEMINI_GENERATE_CONTENT_API_VERSION,
    GEMINI_INTERACTIONS_ENDPOINT,
    _extract_status_code,
    ai_service,
    classify_gemini_error,
    redact_secrets,
)


def probe_model(model: str, api_key: str) -> dict:
    # 1. Interactions REST (stateless store=False)
    try:
        payload = {
            "model": model,
            "input": "Reply with exactly: GEMINI_OK",
            "store": False,
        }
        if settings.GEMINI_THINKING_LEVEL and ("gemini-4" in model or "gemini-3" in model):
            payload["generation_config"] = {
                "thinking_level": settings.GEMINI_THINKING_LEVEL.lower(),
                "temperature": 0.0,
            }
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(
                GEMINI_INTERACTIONS_ENDPOINT,
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                json=payload,
            )
        if resp.status_code == 200:
            text = ai_service._extract_text_from_interactions_dict(resp.json())
            if text:
                return {"model": model, "status": "VERIFIED", "method": "rest_interactions", "detail": f"output={text!r}"}
        info = classify_gemini_error(resp.status_code, resp.text)
        if info["category"] in ("auth", "permission", "quota_global"):
            return {"model": model, "status": info["category"].upper(), "method": "rest_interactions", "detail": info["message"]}
        if info["category"] == "quota_rpd":
            return {"model": model, "status": "QUOTA_RPD", "method": "rest_interactions", "detail": info["message"]}
        if info["category"] == "model_unavailable":
            return {"model": model, "status": "UNAVAILABLE_404", "method": "rest_interactions", "detail": info["message"]}
    except Exception as exc:
        info = classify_gemini_error(None, str(exc))
        if info["category"] in ("auth", "permission", "quota_global"):
            return {"model": model, "status": info["category"].upper(), "method": "rest_interactions", "detail": info["message"]}

    # 2. google-genai SDK generate_content fallback probe
    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                api_version=GEMINI_GENERATE_CONTENT_API_VERSION,
                timeout=20000,
            ),
        )
        resp = client.models.generate_content(
            model=model,
            contents="Reply with exactly: GEMINI_OK",
            config=types.GenerateContentConfig(temperature=0.0),
        )
        text = ai_service._extract_text_from_sdk_response(resp)
        if text:
            return {"model": model, "status": "VERIFIED", "method": "sdk_generate_content", "detail": f"output={text!r}"}
        return {"model": model, "status": "EMPTY", "method": "sdk_generate_content", "detail": "Empty response"}
    except Exception as exc:
        info = classify_gemini_error(_extract_status_code(exc), str(exc))
        return {
            "model": model,
            "status": info["category"].upper(),
            "method": "sdk_generate_content",
            "detail": redact_secrets(info["message"]),
        }


def main() -> int:
    print("=== Gemini Multi-Model Candidate Diagnostic ===")
    key = settings.GEMINI_API_KEY.strip()
    if not key:
        print("ERROR: GEMINI_API_KEY is not configured in environment or .env.")
        return 1

    print(f"GEMINI_API_KEY: SET (length={len(key)})")
    print(f"Primary GEMINI_MODEL: {settings.GEMINI_MODEL}")
    print(f"Fallback GEMINI_FALLBACK_MODELS: {settings.GEMINI_FALLBACK_MODELS}")
    print(f"Max model attempts: {settings.GEMINI_MAX_MODEL_ATTEMPTS}")
    candidates = ai_service.get_gemini_candidates()
    print(f"Candidates: {candidates}\n")

    verified = []
    for model in candidates:
        res = probe_model(model, key)
        print(f" - {res['model']:22s} | {res['status']:16s} | {res['method']:20s} | {res['detail']}")
        if res["status"] == "VERIFIED":
            verified.append(res)
        if res["status"] in ("AUTH", "PERMISSION", "QUOTA_GLOBAL"):
            print("\nStopping probe due to account/authentication/global restriction.")
            return 2

    print(f"\nVerified working models: {len(verified)}/{len(candidates)}")
    return 0 if verified else 3


if __name__ == "__main__":
    raise SystemExit(main())
