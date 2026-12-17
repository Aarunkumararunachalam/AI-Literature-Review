import fitz

from tests.conftest import create_sample_pdf_bytes, register_and_auth_header


def test_pdf_upload_extraction_validation_and_limits(test_env):
    client, _ = test_env
    headers_a, _ = register_and_auth_header(client, "Uploader", "up@uni.edu")
    headers_b, _ = register_and_auth_header(client, "Intruder", "int@uni.edu")

    proj = client.post(
        "/api/projects",
        json={"title": "PDF Processing", "research_topic": "NLP"},
        headers=headers_a,
    ).json()
    pid = proj["id"]

    # Reject non-PDF
    bad_ext = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("notes.txt", b"hello world", "text/plain"))],
        headers=headers_a,
    )
    assert bad_ext.status_code == 400

    # Reject corrupted PDF
    corrupt = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("corrupt.pdf", b"%PDF-1.4 broken binary garbage", "application/pdf"))],
        headers=headers_a,
    )
    assert corrupt.status_code == 400

    # Reject password-protected PDF
    enc_doc = fitz.open()
    enc_doc.new_page().insert_text((72, 72), "Secret")
    enc_bytes = enc_doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
    enc_doc.close()
    enc_res = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("locked.pdf", enc_bytes, "application/pdf"))],
        headers=headers_a,
    )
    assert enc_res.status_code == 400
    assert "password-protected" in enc_res.json()["detail"].lower()

    # Scanned / image-only PDF marks ocr_required gracefully
    scan_doc = fitz.open()
    scan_doc.new_page()  # blank page with no selectable text
    scan_bytes = scan_doc.tobytes()
    scan_doc.close()
    scan_res = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("scanned.pdf", scan_bytes, "application/pdf"))],
        headers=headers_a,
    )
    assert scan_res.status_code == 201
    assert scan_res.json()["uploaded"][0]["extracted_text_status"] == "ocr_required"

    # Valid multi-page PDF upload & extraction
    pdf_bytes = create_sample_pdf_bytes("Transformer Evaluation Study")
    up_res = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("transformer_study.pdf", pdf_bytes, "application/pdf"))],
        headers=headers_a,
    )
    assert up_res.status_code == 201
    uploaded = up_res.json()["uploaded"][0]
    assert uploaded["title"] == "Transformer Evaluation Study"
    assert uploaded["page_count"] == 2
    assert uploaded["extracted_text_status"] == "extracted"
    assert "Transformers" in uploaded["keywords"]

    paper_id = uploaded["id"]

    # Duplicate file rejected
    dup_res = client.post(
        "/api/papers/upload",
        data={"project_id": pid},
        files=[("files", ("transformer_study_copy.pdf", pdf_bytes, "application/pdf"))],
        headers=headers_a,
    )
    assert dup_res.status_code == 400

    # Unauthorized user cannot access or delete
    assert client.get(f"/api/papers/{paper_id}", headers=headers_b).status_code == 403
    assert client.get(f"/api/papers/{paper_id}/download", headers=headers_b).status_code == 403
    assert client.delete(f"/api/papers/{paper_id}", headers=headers_b).status_code == 403

    # Owner can download PDF
    dl = client.get(f"/api/papers/{paper_id}/download", headers=headers_a)
    assert dl.status_code == 200
    assert dl.content.startswith(b"%PDF")
