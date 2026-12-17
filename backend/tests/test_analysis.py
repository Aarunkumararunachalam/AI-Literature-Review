import json

from app.core.config import settings
from app.services.ai_service import ai_service
from tests.conftest import create_sample_pdf_bytes, register_and_auth_header


def test_ai_analysis_modules_and_missing_key_handling(test_env, monkeypatch):
    client, _ = test_env
    headers, _ = register_and_auth_header(client, "Analyst", "analyst@uni.edu")

    proj = client.post(
        "/api/projects",
        json={"title": "LLM Review", "research_topic": "Large Language Models"},
        headers=headers,
    ).json()
    pid = proj["id"]

    pdf1 = create_sample_pdf_bytes("Paper One: GraphRAG")
    pdf2 = create_sample_pdf_bytes("Paper Two: Hybrid Search")
    up = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[
            ("files", ("p1.pdf", pdf1, "application/pdf")),
            ("files", ("p2.pdf", pdf2, "application/pdf")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    p1_id = up.json()["uploaded"][0]["id"]
    p2_id = up.json()["uploaded"][1]["id"]

    # Missing API key returns clear 503 error rather than faking AI output
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    no_key = client.post(f"/api/analysis/summarize/{p1_id}", headers=headers)
    assert no_key.status_code == 503

    # Mock LLM text generation cleanly at the provider transport boundary
    def fake_generate_text(*, system_prompt, user_prompt, preferred_provider=None, temperature=0.2, json_mode=False, response_schema=None):
        if "Summarize the provided paper" in system_prompt:
            return json.dumps(
                {
                    "research_title": "Paper One: GraphRAG",
                    "research_objective": "Improve multi-hop QA over scientific documents.",
                    "problem_statement": "Flat vector retrieval misses cross-document entity links.",
                    "research_methodology": "Constructs an entity graph before community summarization.",
                    "dataset_used": "PubMedQA",
                    "algorithms_or_techniques": "Leiden clustering and dense embeddings",
                    "important_results": "Outperformed baseline vector RAG on multi-hop benchmarks.",
                    "performance_metrics": "F1 = 0.89",
                    "advantages": "Higher global context synthesis.",
                    "limitations": "Increased indexing latency.",
                    "future_research_directions": "Dynamic incremental graph updates.",
                    "conclusion": "GraphRAG improves synthesis on multi-hop questions.",
                }
            )
        if "multi-paper comparative analysis" in system_prompt:
            return json.dumps(
                {
                    "comparison_table": [
                        {
                            "paper_id": p1_id,
                            "paper_title": "Paper One: GraphRAG",
                            "research_objective": "Multi-hop QA",
                            "problem_addressed": "Cross-document synthesis",
                            "methodology": "Graph community clustering",
                            "algorithms": "Leiden + Embeddings",
                            "dataset": "PubMedQA",
                            "evaluation_metrics": "F1",
                            "results": "0.89",
                            "advantages": "Global synthesis",
                            "limitations": "Indexing cost",
                            "research_contributions": "Graph indexing pipeline",
                        },
                        {
                            "paper_id": p2_id,
                            "paper_title": "Paper Two: Hybrid Search",
                            "research_objective": "Exact + semantic recall",
                            "problem_addressed": "Keyword mismatch",
                            "methodology": "BM25 + Dense fusion",
                            "algorithms": "RRF",
                            "dataset": "PubMedQA",
                            "evaluation_metrics": "ROUGE-L",
                            "results": "0.44",
                            "advantages": "Low latency",
                            "limitations": "No entity linking",
                            "research_contributions": "Hybrid scoring",
                        },
                    ],
                    "common_methodologies": ["Dense vector retrieval on PubMedQA"],
                    "different_approaches": ["Graph clustering vs lexical-dense fusion"],
                    "common_findings": ["Hybrid/structured retrieval outperforms vanilla dense search"],
                    "conflicting_findings": ["Latency vs global recall trade-off"],
                    "strong_and_weak_areas": {"strong_areas": ["Evaluation"], "weak_areas": ["Multilingual corpora"]},
                    "overall_comparative_analysis": "Both papers advance RAG beyond single-pass dense retrieval.",
                }
            )
        if "identifying evidence-based research gaps" in system_prompt:
            return json.dumps(
                {
                    "scope_disclaimer": "Gaps are inferred strictly from the 2 analyzed papers in this project.",
                    "common_research_limitations": ["English-only evaluation"],
                    "unaddressed_research_problems": ["Real-time streaming updates"],
                    "dataset_limitations": ["Reliance on PubMedQA"],
                    "methodological_limitations": ["Static index assumptions"],
                    "performance_limitations": ["High graph construction cost"],
                    "unexplored_combinations": ["Combining BM25 hybrid retrieval with lightweight entity graphs"],
                    "gaps": [
                        {
                            "gap_title": "Incremental Graph-Hybrid Indexing",
                            "category": "ai_inferred_opportunity",
                            "detailed_explanation": "Neither paper evaluates combining low-latency hybrid fusion with incremental graph updates.",
                            "supporting_paper_references": ["Paper One: GraphRAG", "Paper Two: Hybrid Search"],
                            "evidence_from_papers": "Paper One notes indexing latency; Paper Two lacks entity linking.",
                            "why_important": "Enables real-time scholarly corpus updates.",
                            "possible_research_direction": "Design incremental RRF + entity-graph indexing.",
                            "suggested_research_question": "How can incremental entity graphs be fused with BM25 without full re-indexing?",
                        }
                    ],
                }
            )
        if "literature survey" in system_prompt:
            return json.dumps(
                {
                    "introduction": "Literature synthesis is critical for evidence-based research.",
                    "background": "RAG combines retrieval with generative language models.",
                    "review_of_existing_research": "Recent studies explore graph and hybrid retrieval.",
                    "paper_wise_contributions": [
                        {"citation": "[1]", "title": "Paper One: GraphRAG", "contribution": "Graph community retrieval."}
                    ],
                    "comparison_of_methodologies": "Graph indexing trades latency for global recall.",
                    "comparative_findings": "Both approaches improve over naive vector search.",
                    "research_limitations": "Evaluations remain confined to English datasets.",
                    "identified_research_gaps": "Incremental hybrid-graph retrieval remains unexplored in this set.",
                    "future_research_directions": "Evaluate streaming updates and multilingual corpora.",
                    "conclusion": "Structured retrieval substantially strengthens automated literature tools.",
                }
            )
        # Peer review
        return json.dumps(
            {
                "disclaimer": "This is an AI-generated educational simulation, not an official academic peer review.",
                "overall_score": 82,
                "criterion_scores": {
                    "originality_within_context": 80,
                    "problem_clarity": 85,
                    "literature_review_quality": 78,
                    "methodology": 84,
                    "technical_contribution": 83,
                    "experimental_evaluation": 80,
                    "result_interpretation": 82,
                    "writing_quality": 85,
                    "limitations_discussion": 77,
                },
                "strengths": ["Clear problem formulation"],
                "weaknesses": ["Limited to a single benchmark"],
                "missing_information": ["Ablation on chunk size"],
                "suggestions_for_improvement": ["Add runtime latency benchmarks"],
                "detailed_reviewer_comments": "Solid empirical evaluation with clear methodology.",
                "recommendation": "Minor Revision",
            }
        )

    monkeypatch.setattr(ai_service, "generate_text", fake_generate_text)

    # Summarize & edit
    sum_res = client.post(f"/api/analysis/summarize/{p1_id}", headers=headers)
    assert sum_res.status_code == 200
    assert sum_res.json()["summary_content"]["performance_metrics"] == "F1 = 0.89"

    edited = sum_res.json()["summary_content"]
    edited["notes"] = "ignored"
    edited["limitations"] = "Updated limitation note."
    upd_sum = client.put(f"/api/analysis/summary/{p1_id}", json={"summary_content": edited}, headers=headers)
    assert upd_sum.status_code == 200
    assert upd_sum.json()["summary_content"]["limitations"] == "Updated limitation note."

    # Compare
    cmp_res = client.post(f"/api/analysis/compare/{pid}", json={"paper_ids": [p1_id, p2_id]}, headers=headers)
    assert cmp_res.status_code == 200
    assert len(cmp_res.json()["comparison_content"]["comparison_table"]) == 2

    # Research Gaps
    gap_res = client.post(f"/api/analysis/research-gaps/{pid}", json={"paper_ids": [p1_id, p2_id]}, headers=headers)
    assert gap_res.status_code == 200
    assert len(gap_res.json()["gap_analysis"]["gaps"]) == 1

    # Literature Survey
    surv_res = client.post(
        f"/api/analysis/literature-survey/{pid}",
        json={"paper_ids": [p1_id, p2_id], "title": "RAG Synthesis", "citation_style": "IEEE"},
        headers=headers,
    )
    assert surv_res.status_code == 200
    assert surv_res.json()["citation_style"] == "IEEE"
    assert len(surv_res.json()["content"]["references"]) == 2

    # Peer Review
    pr_res = client.post(f"/api/analysis/peer-review/{p1_id}", json={"focus_notes": "Check ablations"}, headers=headers)
    assert pr_res.status_code == 200
    assert pr_res.json()["overall_score"] == 82
    assert pr_res.json()["recommendation"] == "Minor Revision"
