import sys
from pathlib import Path

import fitz
import mongomock
import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.database import db_manager  # noqa: E402
from app.main import app  # noqa: E402
from app.services.rag_service import rag_service  # noqa: E402
from app.services.storage_service import storage_service  # noqa: E402


class DeterministicEmbedder:
    """Fast deterministic 16-d embedder for isolated automated RAG tests."""

    def _vec(self, text: str):
        tokens = text.lower().split()
        vec = [0.0] * 16
        for tok in tokens:
            idx = sum(ord(c) for c in tok) % 16
            vec[idx] += 1.0
        norm = sum(x * x for x in vec) ** 0.5 or 1.0
        return [x / norm for x in vec]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str):
        return self._vec(text)


@pytest.fixture()
def test_env(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    text_dir = tmp_path / "extracted"
    reports_dir = tmp_path / "reports"
    chroma_dir = tmp_path / "chroma"
    for d in (upload_dir, text_dir, reports_dir, chroma_dir):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(storage_service, "upload_dir", upload_dir)
    monkeypatch.setattr(storage_service, "text_dir", text_dir)
    monkeypatch.setattr(storage_service, "reports_dir", reports_dir)

    mock_client = mongomock.MongoClient()
    mock_db = mock_client["test_ai_literature_review"]
    db_manager.set_test_db(mock_db, is_mock=True)

    rag_service.reset_client(str(chroma_dir))
    monkeypatch.setattr(rag_service, "embedder", DeterministicEmbedder())

    with TestClient(app) as client:
        yield client, mock_db


def create_sample_pdf_bytes(title: str = "Deep Learning for Literature Analysis", body_pages=None) -> bytes:
    doc = fitz.open()
    pages = body_pages or [
        (
            f"{title}\n\n"
            "Abstract\n"
            "This study investigates transformer-based retrieval augmented generation for academic literature synthesis.\n"
            "Keywords: Transformers, RAG, Literature Review, NLP\n\n"
            "1. Introduction\n"
            "Automated literature review systems accelerate evidence synthesis across biomedical and computer science domains."
        ),
        (
            "2. Methodology and Dataset\n"
            "We evaluated RoBERTa and DeBERTa on the PubMedQA dataset of 1,000 expert-annotated papers.\n"
            "Performance metrics include F1-score of 0.89 and ROUGE-L of 0.44.\n"
            "Limitations: Limited to English-language open-access manuscripts.\n"
            "References\n"
            "[1] Vaswani et al., Attention Is All You Need, NeurIPS 2017."
        ),
    ]
    for content in pages:
        page = doc.new_page()
        page.insert_text((72, 72), content, fontsize=11)
    doc.set_metadata({"title": title, "author": "Ada Lovelace, Alan Turing"})
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def register_and_auth_header(client: TestClient, name: str, email: str, password: str = "Research123"):
    resp = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, resp.json()["user"]
