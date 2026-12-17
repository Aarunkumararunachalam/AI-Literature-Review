"""Real external-service integration tests (no AI/search/embedding mocks)."""

import asyncio
import io
import shutil
import tempfile
from pathlib import Path

import fitz
import pytest
from docx import Document

from app.core.config import settings
from app.core.database import DatabaseManager, DatabaseUnavailableError
from app.services.analysis_service import analysis_service
from app.services.citation_service import citation_service
from app.services.pdf_service import pdf_service
from app.services.rag_service import rag_service
from app.services.report_service import report_service
from app.services.search_service import academic_search_service
from app.services.storage_service import storage_service
from tests.fixtures_plant_pdfs import build_plant_disease_pdf_fixtures


@pytest.mark.live
def test_live_mongodb_atlas_connection_check():
    if not settings.MONGODB_URI.strip():
        pytest.skip("MONGODB_URI not configured")
    mgr = DatabaseManager()
    try:
        db = mgr.connect()
        assert mgr.is_mock is False
        assert db.admin.command("ping")["ok"] == 1.0
        mgr.close()
    except DatabaseUnavailableError as exc:
        pytest.fail(f"Configured MongoDB Atlas unreachable: {exc}")


@pytest.mark.live
def test_live_academic_search_real_http():
    academic_search_service._cache.clear()
    res = asyncio.run(academic_search_service.search("plant leaf disease detection machine learning", limit=10))
    assert res["total"] >= 5
    sources_ok = [k for k, v in res["sources_status"].items() if v["ok"]]
    assert len(sources_ok) >= 1, f"All academic search sources failed: {res['sources_status']}"
    titles = [r["title"].lower() for r in res["results"]]
    assert len(titles) == len(set(titles))


@pytest.mark.live
def test_live_gemini_and_real_rag_pipeline():
    if not settings.GEMINI_API_KEY.strip():
        pytest.skip("GEMINI_API_KEY not configured")

    fixtures = build_plant_disease_pdf_fixtures()
    td = tempfile.mkdtemp(prefix="sf_live_suite_")
    orig_text_dir = storage_service.text_dir
    try:
        storage_service.text_dir = Path(td)
        rag_service.reset_client(td)
        # Ensure real SentenceTransformers embedder is active
        from app.services.rag_service import EmbeddingProvider

        rag_service.embedder = EmbeddingProvider()

        papers = []
        for idx, (fname, title, pdf_bytes) in enumerate(fixtures, start=1):
            extracted = pdf_service.extract_from_bytes(pdf_bytes, fname)
            assert extracted["page_count"] == 2
            assert extracted["extracted_text_status"] == "extracted"
            pid = f"plant_paper_{idx}"
            storage_service.save_extracted_text(pid, extracted)
            papers.append(
                {
                    "_id": pid,
                    "title": extracted["title"],
                    "authors": extracted["authors"],
                    "abstract": extracted["abstract"],
                    "publication_year": 2024,
                    "venue": "Synthetic Fixture",
                    "source": "PDF Upload",
                }
            )

        # 1. Live summarization of Paper 1
        sum1 = analysis_service.summarize_paper(papers[0])
        assert sum1["research_title"]
        assert "svm" in (sum1["algorithms_or_techniques"] + " " + sum1["important_results"]).lower()
        summaries_map = {papers[0]["_id"]: sum1}

        # 2. Live multi-paper comparison
        comp = analysis_service.compare_papers(papers, summaries_map)
        assert len(comp["comparison_table"]) >= 3
        assert comp["overall_comparative_analysis"]

        # 3. Live research gap analysis
        gaps = analysis_service.analyze_research_gaps(papers, summaries_map)
        assert len(gaps["gaps"]) >= 1
        assert gaps["scope_disclaimer"]

        # 4. Live literature survey
        survey = analysis_service.generate_literature_survey(
            project={"title": "Plant Leaf Disease", "research_topic": "Plant Leaf Disease Detection"},
            papers=papers,
            summaries_by_paper_id=summaries_map,
            survey_title="Survey on Plant Leaf Disease Detection",
            citation_style="APA",
        )
        assert len(survey["introduction"]) > 40
        assert len(survey["references"]) == 3

        # 5. Live peer review
        review = analysis_service.simulate_peer_review(papers[2], focus_notes="Check XAI evaluation")
        assert 0 <= review["overall_score"] <= 100
        assert review["recommendation"] in ("Accept", "Minor Revision", "Major Revision", "Reject")

        # 6. Live ChromaDB indexing + 5 RAG questions + cross-user isolation
        idx_res = rag_service.index_project_papers(
            user_id="live_user_a",
            project_id="live_plant_proj",
            papers=papers,
        )
        assert idx_res["indexed_papers"] == 3
        assert idx_res["total_chunks"] >= 3

        assert (
            rag_service.retrieve(
                user_id="live_user_b",
                project_id="live_plant_proj",
                question="transfer learning",
                top_k=3,
            )
            == []
        )

        questions = [
            ("What machine-learning algorithms are discussed in the uploaded papers?", "svm"),
            ("Which paper discusses transfer learning?", "resnet"),
            ("What are the limitations of classical machine learning?", "feature"),
            ("Why is explainability important in plant disease detection?", "grad-cam"),
            ("What research opportunities can be identified across the three papers?", "field"),
        ]
        for q, expected_kw in questions:
            ans = rag_service.answer_question(
                user_id="live_user_a",
                project_id="live_plant_proj",
                question=q,
                chat_history=[],
                top_k=6,
            )
            assert ans["retrieved_count"] > 0
            assert len(ans["sources"]) > 0
            assert ans["answer"].strip()
            assert expected_kw in ans["answer"].lower() or len(ans["answer"]) > 50

        # 7. Citations + PDF/DOCX reports
        for style in ("IEEE", "APA", "MLA"):
            c = citation_service.format_paper(papers[0], style, index_num=1)
            assert c["full_reference"]

        payload = report_service.build_report_payload(
            report_type="complete_report",
            project={"title": "Plant Disease Live", "research_topic": "Plant Leaf Disease Detection"},
            papers=papers,
            summaries=[{"summary_content": sum1}],
            comparison={"comparison_content": comp},
            gaps={"gap_analysis": gaps},
            survey={"citation_style": "APA", "content": survey},
        )
        pdf_bytes = report_service.generate_pdf_bytes(payload)
        docx_bytes = report_service.generate_docx_bytes(payload)
        parsed_pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
        assert len(parsed_pdf) >= 1
        parsed_pdf.close()
        parsed_docx = Document(io.BytesIO(docx_bytes))
        assert len(parsed_docx.paragraphs) >= 10
    finally:
        storage_service.text_dir = orig_text_dir
        rag_service._client = None
        shutil.rmtree(td, ignore_errors=True)
