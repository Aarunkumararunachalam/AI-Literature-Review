from tests.conftest import register_and_auth_header


def test_citation_generation_ieee_apa_mla(test_env):
    client, _ = test_env
    headers, _ = register_and_auth_header(client, "Citer", "cite@uni.edu")

    proj = client.post(
        "/api/projects",
        json={"title": "Citation Project", "research_topic": "Attention"},
        headers=headers,
    ).json()

    paper_res = client.post(
        "/api/search/add-paper",
        json={
            "project_id": proj["id"],
            "title": "Attention Is All You Need",
            "authors": ["Ashish Vaswani", "Noam Shazeer"],
            "abstract": "Transformer architecture.",
            "publication_year": 2017,
            "venue": "Advances in Neural Information Processing Systems",
            "doi": "10.5555/3295222.3295349",
            "source": "Semantic Scholar",
            "volume": "30",
            "pages": "5998-6008",
            "fetch_pdf": False,
        },
        headers=headers,
    )
    assert paper_res.status_code == 201
    paper_id = paper_res.json()["id"]

    for style, expected_substr in [
        ("IEEE", "[1]"),
        ("APA", "(Vaswani & Shazeer, 2017)"),
        ("MLA", "(Vaswani and Shazeer)"),
    ]:
        res = client.post(
            "/api/citations/generate",
            json={"project_id": proj["id"], "paper_ids": [paper_id], "style": style},
            headers=headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["count"] == 1
        assert expected_substr in body["citations"][0]["in_text"]
        assert "10.5555/3295222.3295349" in body["citations"][0]["full_reference"]
