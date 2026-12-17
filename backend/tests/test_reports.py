import io
import json

import fitz
from docx import Document

from app.services.ai_service import ai_service
from tests.conftest import create_sample_pdf_bytes, register_and_auth_header


def test_pdf_and_docx_report_generation_and_download(test_env, monkeypatch):
    client, _ = test_env
    headers_a, _ = register_and_auth_header(client, "Reporter", "rep@uni.edu")
    headers_b, _ = register_and_auth_header(client, "Other", "other@uni.edu")

    proj = client.post(
        "/api/projects",
        json={"title": "Report Project", "research_topic": "Neural Retrieval"},
        headers=headers_a,
    ).json()
    pid = proj["id"]

    pdf_bytes = create_sample_pdf_bytes("Neural Retrieval Benchmark")
    up = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("neural.pdf", pdf_bytes, "application/pdf"))],
        headers=headers_a,
    )
    paper_id = up.json()["uploaded"][0]["id"]

    monkeypatch.setattr(
        ai_service,
        "generate_text",
        lambda **_kwargs: json.dumps(
            {
                "research_title": "Neural Retrieval Benchmark",
                "research_objective": "Benchmark dense retrievers.",
                "problem_statement": "Zero-shot generalization.",
                "research_methodology": "Contrastive training.",
                "dataset_used": "BEIR",
                "algorithms_or_techniques": "Bi-encoder",
                "important_results": "Consistent recall gains.",
                "performance_metrics": "nDCG@10 = 0.52",
                "advantages": "Fast ANN search.",
                "limitations": "Domain shift sensitivity.",
                "future_research_directions": "Cross-lingual adaptation.",
                "conclusion": "Dense retrievers scale efficiently.",
            }
        ),
    )

    assert client.post(f"/api/analysis/summarize/{paper_id}", headers=headers_a).status_code == 200

    # Generate PDF report
    pdf_rep = client.post(
        "/api/reports/generate",
        json={"project_id": pid, "report_type": "individual_summary", "format": "pdf", "paper_id": paper_id},
        headers=headers_a,
    )
    assert pdf_rep.status_code == 201
    pdf_rep_id = pdf_rep.json()["id"]

    dl_pdf = client.get(f"/api/reports/{pdf_rep_id}/download", headers=headers_a)
    assert dl_pdf.status_code == 200
    assert dl_pdf.content.startswith(b"%PDF")
    parsed_pdf = fitz.open(stream=dl_pdf.content, filetype="pdf")
    assert len(parsed_pdf) >= 1
    assert "Neural Retrieval Benchmark" in parsed_pdf[0].get_text()
    parsed_pdf.close()

    # Generate DOCX report
    docx_rep = client.post(
        "/api/reports/generate",
        json={"project_id": pid, "report_type": "complete_report", "format": "docx"},
        headers=headers_a,
    )
    assert docx_rep.status_code == 201
    docx_rep_id = docx_rep.json()["id"]

    dl_docx = client.get(f"/api/reports/{docx_rep_id}/download", headers=headers_a)
    assert dl_docx.status_code == 200
    doc = Document(io.BytesIO(dl_docx.content))
    full_docx_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Complete Research Analysis Report" in full_docx_text

    # Authorization check on report download
    assert client.get(f"/api/reports/{pdf_rep_id}/download", headers=headers_b).status_code == 403
