from app.services.search_service import academic_search_service
from tests.conftest import register_and_auth_header


def test_academic_search_deduplication_partial_failure_and_add(test_env, monkeypatch):
    client, _ = test_env
    headers, _ = register_and_auth_header(client, "Searcher", "search@uni.edu")

    proj = client.post(
        "/api/projects",
        json={"title": "RAG Survey", "research_topic": "Retrieval Augmented Generation"},
        headers=headers,
    ).json()

    async def fake_s2(_client, _query, _limit):
        return [
            {
                "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
                "authors": ["Patrick Lewis", "Ethan Perez"],
                "abstract": "We explore RAG models combining parametric and non-parametric memory.",
                "publication_year": 2020,
                "venue": "NeurIPS",
                "doi": "10.5555/rag2020",
                "external_id": "s2_1",
                "source": "Semantic Scholar",
                "url": "https://semanticscholar.org/paper/s2_1",
                "pdf_url": None,
                "pdf_available": False,
                "citation_count": 5000,
                "volume": None,
                "issue": None,
                "pages": None,
            }
        ]

    async def fake_arxiv(_client, _query, _limit):
        # Duplicate title + another distinct paper
        return [
            {
                "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
                "authors": ["Patrick Lewis"],
                "abstract": "Duplicate entry from arXiv",
                "publication_year": 2020,
                "venue": "arXiv",
                "doi": None,
                "external_id": "arxiv:2005.11401",
                "source": "arXiv",
                "url": "https://arxiv.org/abs/2005.11401",
                "pdf_url": "https://arxiv.org/pdf/2005.11401.pdf",
                "pdf_available": True,
                "citation_count": None,
                "volume": None,
                "issue": None,
                "pages": None,
            },
            {
                "title": "Self-RAG: Learning to Retrieve, Generate, and Critique",
                "authors": ["Akari Asai"],
                "abstract": "Self-reflective retrieval augmented generation framework.",
                "publication_year": 2023,
                "venue": "ICLR",
                "doi": "10.48550/arXiv.2310.11511",
                "external_id": "arxiv:2310.11511",
                "source": "arXiv",
                "url": "https://arxiv.org/abs/2310.11511",
                "pdf_url": None,
                "pdf_available": False,
                "citation_count": None,
                "volume": None,
                "issue": None,
                "pages": None,
            },
        ]

    async def fake_crossref_fail(_client, _query, _limit):
        raise RuntimeError("Crossref upstream timeout")

    academic_search_service._cache.clear()
    monkeypatch.setattr(academic_search_service, "_search_semantic_scholar", fake_s2)
    monkeypatch.setattr(academic_search_service, "_search_arxiv", fake_arxiv)
    monkeypatch.setattr(academic_search_service, "_search_crossref", fake_crossref_fail)

    resp = client.get("/api/search/papers?q=retrieval+augmented+generation&limit=10", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2  # Deduplicated from 3 -> 2
    assert body["sources_status"]["semantic_scholar"]["ok"] is True
    assert body["sources_status"]["crossref"]["ok"] is False

    # Add paper without PDF (metadata only)
    paper_payload = body["results"][0]
    paper_payload["project_id"] = proj["id"]
    paper_payload["fetch_pdf"] = False
    add_res = client.post("/api/search/add-paper", json=paper_payload, headers=headers)
    assert add_res.status_code == 201
    assert add_res.json()["extracted_text_status"] == "metadata_only"

    # Duplicate DOI rejected
    dup_res = client.post("/api/search/add-paper", json=paper_payload, headers=headers)
    assert dup_res.status_code == 409
