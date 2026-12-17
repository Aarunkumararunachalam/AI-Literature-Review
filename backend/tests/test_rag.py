from app.services.ai_service import ai_service
from app.services.rag_service import rag_service
from tests.conftest import create_sample_pdf_bytes, register_and_auth_header


def test_rag_indexing_isolation_retrieval_and_chat_history(test_env, monkeypatch):
    client, _ = test_env
    headers_a, user_a = register_and_auth_header(client, "User A", "raga@uni.edu")
    headers_b, _ = register_and_auth_header(client, "User B", "ragb@uni.edu")

    proj_a = client.post(
        "/api/projects",
        json={"title": "RAG Project A", "research_topic": "Medical NLP"},
        headers=headers_a,
    ).json()
    pid = proj_a["id"]

    pdf_bytes = create_sample_pdf_bytes("Clinical RAG Evaluation")
    up = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("clinical_rag.pdf", pdf_bytes, "application/pdf"))],
        headers=headers_a,
    )
    assert up.status_code == 201
    paper_id = up.json()["uploaded"][0]["id"]

    # Index into ChromaDB
    idx_res = client.post(
        f"/api/rag/index/{pid}",
        json={"chunk_size": 500, "chunk_overlap": 50},
        headers=headers_a,
    )
    assert idx_res.status_code == 200
    idx_body = idx_res.json()
    assert idx_body["indexed_papers"] == 1
    assert idx_body["total_chunks"] >= 2

    # Verify ChromaDB metadata and cross-user isolation directly
    chunks_a = rag_service.retrieve(
        user_id=user_a["id"], project_id=pid, question="PubMedQA F1 score", top_k=4
    )
    assert len(chunks_a) > 0
    assert chunks_a[0]["paper_id"] == paper_id
    assert chunks_a[0]["page_number"] in (1, 2)

    chunks_wrong_user = rag_service.retrieve(
        user_id="different-user-id", project_id=pid, question="PubMedQA", top_k=4
    )
    assert chunks_wrong_user == []

    # Mock LLM answer generation
    monkeypatch.setattr(
        ai_service,
        "generate_text",
        lambda **_kwargs: "Based on [Clinical RAG Evaluation, p. 2], the study achieved F1-score of 0.89 on PubMedQA.",
    )

    chat_res = client.post(
        "/api/rag/chat",
        json={"project_id": pid, "question": "What dataset and F1 score were reported?"},
        headers=headers_a,
    )
    assert chat_res.status_code == 200
    chat_body = chat_res.json()
    assert "0.89" in chat_body["answer"]
    assert len(chat_body["sources"]) > 0
    assert chat_body["sources"][0]["page_number"] in (1, 2)

    # Chat history saved & isolated
    hist_a = client.get(f"/api/rag/history/{pid}", headers=headers_a)
    assert hist_a.status_code == 200
    assert len(hist_a.json()) == 1
    assert len(hist_a.json()[0]["messages"]) == 2

    # User B forbidden from User A's RAG history/chat
    assert client.get(f"/api/rag/history/{pid}", headers=headers_b).status_code == 403
    assert (
        client.post(
            "/api/rag/chat",
            json={"project_id": pid, "question": "Leak data"},
            headers=headers_b,
        ).status_code
        == 403
    )
