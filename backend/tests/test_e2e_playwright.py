import io
import os
import subprocess
import sys
import time
from pathlib import Path

import fitz
import httpx
import pytest
from docx import Document
from playwright.sync_api import sync_playwright

from tests.fixtures_plant_pdfs import build_plant_disease_pdf_fixtures

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"


def _wait_for_url(url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise TimeoutError(f"Service at {url} did not become ready within {timeout}s")


@pytest.mark.e2e
def test_full_plant_disease_e2e_flow(tmp_path):
    fixtures = build_plant_disease_pdf_fixtures()
    pdf_paths = []
    for fname, _title, pdf_bytes in fixtures:
        p = tmp_path / fname
        p.write_bytes(pdf_bytes)
        pdf_paths.append(p)

    bad_txt_path = tmp_path / "invalid_upload.txt"
    bad_txt_path.write_text("Not a PDF document", encoding="utf-8")

    env = os.environ.copy()
    env["MONGODB_URI"] = ""
    env["ALLOW_LOCAL_DB_FALLBACK"] = "true"
    env["UPLOAD_DIRECTORY"] = str(tmp_path / "uploads")
    env["EXTRACTED_TEXT_DIRECTORY"] = str(tmp_path / "extracted")
    env["REPORTS_DIRECTORY"] = str(tmp_path / "reports")
    env["CHROMA_PERSIST_DIRECTORY"] = str(tmp_path / "chroma")
    env["FRONTEND_URL"] = "http://127.0.0.1:5174"

    frontend_env = os.environ.copy()
    frontend_env["VITE_PROXY_TARGET"] = "http://127.0.0.1:8001"
    vite_js = str(FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js")

    backend_log = open(tmp_path / "backend.log", "w", encoding="utf-8")
    frontend_log = open(tmp_path / "frontend.log", "w", encoding="utf-8")

    backend_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8001"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=backend_log,
        stderr=subprocess.STDOUT,
    )
    frontend_proc = subprocess.Popen(
        ["node", vite_js, "preview", "--host", "127.0.0.1", "--port", "5174", "--strictPort"],
        cwd=str(FRONTEND_DIR),
        env=frontend_env,
        stdout=frontend_log,
        stderr=subprocess.STDOUT,
    )

    try:
        _wait_for_url("http://127.0.0.1:8001/api/health", timeout=25)
        _wait_for_url("http://127.0.0.1:5174/login", timeout=25)

        console_errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                channel="msedge",
                args=["--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage"],
            )
            context = browser.new_context(viewport={"width": 1280, "height": 850}, accept_downloads=True)
            pg = context.new_page()
            pg.on("pageerror", lambda err: console_errors.append(str(err)))

            # Test A: Register -> Dashboard -> Logout -> Invalid Login -> Valid Re-login
            pg.goto("http://127.0.0.1:5174/register", wait_until="domcontentloaded")
            pg.wait_for_selector("#reg-name", timeout=15000)
            pg.fill("#reg-name", "Dr. Plant Researcher")
            pg.fill("#reg-email", "plant.e2e@uni.edu")
            pg.fill("#reg-password", "Research2026")
            pg.fill("#reg-confirm", "Research2026")
            pg.click("button[type='submit']")
            pg.wait_for_url("**/dashboard", timeout=15000)
            pg.wait_for_selector("text=Research Workspace Dashboard", timeout=10000)

            pg.click("aside button:has-text('Logout')")
            pg.wait_for_selector("text=Sign out of ScholarForge AI?")
            pg.click("div.fixed button:has-text('Logout')")
            pg.wait_for_url("**/login", timeout=10000)

            pg.fill("#login-email", "plant.e2e@uni.edu")
            pg.fill("#login-password", "WrongPass99")
            pg.click("button[type='submit']")
            pg.wait_for_selector("text=Invalid email or password.", timeout=10000)

            pg.fill("#login-password", "Research2026")
            pg.click("button[type='submit']")
            pg.wait_for_url("**/dashboard", timeout=15000)
            pg.wait_for_selector("text=Research Workspace Dashboard", timeout=10000)

            # Test B: Project creation and editing
            pg.click("a[href='/projects']")
            pg.wait_for_url("**/projects")
            pg.fill("#proj-title", "Machine Learning-Based Plant Leaf Disease Detection and Classification")
            pg.fill("#proj-topic", "Plant leaf disease detection using ML, CNN, and XAI")
            pg.fill("#proj-desc", "Initial project description")
            pg.click("button:has-text('Create Project')")
            pg.wait_for_selector("h3:has-text('Machine Learning-Based Plant Leaf Disease Detection and Classification')", timeout=10000)

            pg.click("button[aria-label^='Edit Machine Learning-Based Plant Leaf Disease']")
            pg.fill("#proj-desc", "Updated scope: Classical ML, Transfer Learning CNNs, and Lightweight XAI")
            pg.click("button:has-text('Save Changes')")
            pg.wait_for_selector("text=Research project updated.", timeout=10000)

            # Test C: Academic search (real arXiv/Crossref HTTP)
            pg.click("a[href='/search']")
            pg.wait_for_url("**/search")
            pg.fill("main input[type='text']", "plant leaf disease detection")
            pg.click("main button:has-text('Search')")
            pg.wait_for_selector("button:has-text('Add to Project')", timeout=25000)
            pg.locator("button:has-text('Add to Project')").first.click()
            pg.wait_for_selector("text=Added to Project", timeout=30000)

            # Test D: PDF Upload (3 synthetic PDFs + duplicate + invalid .txt check)
            pg.click("a[href='/upload']")
            pg.wait_for_url("**/upload")
            pg.set_input_files("input[type='file'][multiple]", [str(x) for x in pdf_paths])
            pg.wait_for_selector("text=Uploaded and extracted 3 paper(s).", timeout=20000)
            pg.wait_for_selector("text=Classical Machine Learning Approaches for Plant Leaf Disease Detection", timeout=10000)

            # Duplicate upload check
            pg.set_input_files("input[type='file'][multiple]", [str(pdf_paths[0])])
            pg.wait_for_selector("text=Duplicate PDF file already exists in this project.", timeout=10000)

            # Invalid non-PDF upload check
            pg.set_input_files("input[type='file'][multiple]", [str(bad_txt_path)])
            pg.wait_for_selector("text=is not a PDF file", timeout=10000)

            # Test E: Real Gemini AI workflows (Summarize, Compare, Gaps, Survey, Peer Review)
            pg.locator("button:text-is('Summarize')").first.click()
            pg.wait_for_selector("text=Structured 12-Point Paper Analysis", timeout=120000)

            pg.click("a[href='/compare']")
            pg.wait_for_url("**/compare")
            pg.wait_for_selector("button:has-text('Generate Comparison')", timeout=10000)
            pg.click("button:has-text('Generate Comparison')")
            pg.wait_for_selector("h3:has-text('Side-by-Side Comparison Matrix')", timeout=90000)

            pg.click("a[href='/research-gaps']")
            pg.wait_for_url("**/research-gaps")
            pg.wait_for_selector("button:has-text('Analyze Research Gaps')", timeout=10000)
            pg.click("button:has-text('Analyze Research Gaps')")
            pg.wait_for_selector("text=Identified Potential Research Gaps", timeout=90000)

            pg.click("a[href='/literature-survey']")
            pg.wait_for_url("**/literature-survey")
            pg.wait_for_selector("button:has-text('Generate Literature Survey')", timeout=10000)
            pg.click("button:has-text('Generate Literature Survey')")
            pg.wait_for_selector("text=1. Introduction", timeout=90000)

            pg.click("a[href='/peer-review']")
            pg.wait_for_url("**/peer-review")
            pg.wait_for_selector("button:has-text('Simulate Peer Review')", timeout=10000)
            pg.click("button:has-text('Simulate Peer Review')")
            pg.wait_for_selector("text=Overall Score", timeout=90000)

            # Test F: Real ChromaDB RAG Indexing & Live Gemini RAG Chat
            pg.click("a[href='/rag-chat']")
            pg.wait_for_url("**/rag-chat")
            pg.wait_for_selector("button:has-text('Index Papers for RAG')", timeout=10000)
            pg.click("button:has-text('Index Papers for RAG')")
            pg.wait_for_selector("text=vector chunks in ChromaDB", timeout=90000)

            pg.fill(
                "input[placeholder*='Ask a question']",
                "Which paper discusses transfer learning and why is explainability important in plant disease detection?",
            )
            pg.click("button:has-text('Send')")
            pg.wait_for_selector("text=Retrieved Sources", timeout=90000)

            # Test G: Citations (IEEE, APA 7, MLA 9)
            pg.click("a[href='/citations']")
            pg.wait_for_url("**/citations")
            pg.click("button:has-text('Generate Citations')")
            pg.wait_for_selector("text=Formatted Citations (IEEE)", timeout=10000)
            pg.click("button:has-text('APA 7th')")
            pg.wait_for_selector("text=Formatted Citations (APA)", timeout=10000)
            pg.click("button:has-text('MLA 9th')")
            pg.wait_for_selector("text=Formatted Citations (MLA)", timeout=10000)

            # Test H: Reports (Generate & download PDF and DOCX)
            pg.click("a[href='/reports']")
            pg.wait_for_url("**/reports")
            pg.click("button:has-text('Generate')")
            pg.wait_for_selector("button:has-text('Download PDF')", timeout=20000)
            with pg.expect_download() as dl_pdf_info:
                pg.locator("button:has-text('Download PDF')").first.click()
            dl_pdf_path = dl_pdf_info.value.path()
            parsed_pdf = fitz.open(str(dl_pdf_path))
            assert len(parsed_pdf) >= 1
            assert "Complete Research Analysis Report" in parsed_pdf[0].get_text()
            parsed_pdf.close()

            pg.select_option("#rep-format", "docx")
            pg.click("button:has-text('Generate')")
            pg.wait_for_selector("button:has-text('Download DOCX')", timeout=20000)
            with pg.expect_download() as dl_docx_info:
                pg.locator("button:has-text('Download DOCX')").first.click()
            dl_docx_path = dl_docx_info.value.path()
            parsed_docx = Document(str(dl_docx_path))
            assert any("Complete Research Analysis Report" in para.text for para in parsed_docx.paragraphs)

            # Test I: Page reload & navigation persistence + Settings check
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector("text=Research Reports (PDF & DOCX)", timeout=15000)
            pg.click("a[href='/settings']")
            pg.wait_for_url("**/settings")
            pg.wait_for_selector("text=Gemini Multi-Model Failover & Cooldown Status", timeout=10000)
            pg.wait_for_selector("text=gemini-3.8-flash", timeout=10000)

            pg.click("a[href='/rag-chat']")
            pg.wait_for_url("**/rag-chat")
            pg.wait_for_selector("text=Retrieved Sources", timeout=15000)

            # Test J: API Security checks (401 invalid JWT + 403 cross-user project isolation)
            assert httpx.get("http://127.0.0.1:8001/api/projects", headers={"Authorization": "Bearer invalid.jwt"}).status_code == 401
            reg_b = httpx.post(
                "http://127.0.0.1:8001/api/auth/register",
                json={"name": "User B", "email": "userb.sec@uni.edu", "password": "Password123"},
            )
            assert reg_b.status_code == 201
            tok_b = reg_b.json()["access_token"]
            proj_id = pg.evaluate("localStorage.getItem('sf_active_project')")
            assert proj_id
            assert (
                httpx.get(
                    f"http://127.0.0.1:8001/api/projects/{proj_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                ).status_code
                == 403
            )

            browser.close()

        assert console_errors == [], f"Uncaught browser errors: {console_errors}"
    finally:
        backend_proc.terminate()
        frontend_proc.terminate()
        try:
            backend_proc.wait(timeout=5)
        except Exception:
            backend_proc.kill()
        try:
            frontend_proc.wait(timeout=5)
        except Exception:
            frontend_proc.kill()
        backend_log.close()
        frontend_log.close()


@pytest.mark.e2e
def test_database_unavailable_ui_error_handling(tmp_path):
    """Verify UI handles HTTP 503 database unavailability safely without leaking URI secrets."""
    env = os.environ.copy()
    env["MONGODB_URI"] = "mongodb://baduser:supersecretpw@127.0.0.1:27099/testdb"
    env["ALLOW_LOCAL_DB_FALLBACK"] = "false"
    env["FRONTEND_URL"] = "http://127.0.0.1:5175"

    frontend_env = os.environ.copy()
    frontend_env["VITE_PROXY_TARGET"] = "http://127.0.0.1:8002"
    vite_js = str(FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js")

    b_log = open(tmp_path / "b.log", "w", encoding="utf-8")
    f_log = open(tmp_path / "f.log", "w", encoding="utf-8")

    b_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8002"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=b_log,
        stderr=subprocess.STDOUT,
    )
    f_proc = subprocess.Popen(
        ["node", vite_js, "preview", "--host", "127.0.0.1", "--port", "5175", "--strictPort"],
        cwd=str(FRONTEND_DIR),
        env=frontend_env,
        stdout=f_log,
        stderr=subprocess.STDOUT,
    )
    try:
        _wait_for_url("http://127.0.0.1:8002/api/health", timeout=35)
        _wait_for_url("http://127.0.0.1:5175/login", timeout=25)

        health = httpx.get("http://127.0.0.1:8002/api/health").json()
        assert health["database_mode"] == "mongodb_unavailable"

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                channel="msedge",
                args=["--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage"],
            )
            pg = browser.new_page()
            pg.goto("http://127.0.0.1:5175/login", wait_until="domcontentloaded")
            pg.wait_for_selector("#login-email", timeout=10000)
            pg.fill("#login-email", "test@uni.edu")
            pg.fill("#login-password", "Password123")
            pg.click("button[type='submit']")
            pg.wait_for_selector("text=Could not connect to the configured MongoDB database", timeout=15000)
            body_text = pg.inner_text("body")
            assert "supersecretpw" not in body_text
            browser.close()
    finally:
        b_proc.terminate()
        f_proc.terminate()
        try:
            b_proc.wait(timeout=5)
        except Exception:
            b_proc.kill()
        try:
            f_proc.wait(timeout=5)
        except Exception:
            f_proc.kill()
        b_log.close()
        f_log.close()
