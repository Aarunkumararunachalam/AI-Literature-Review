# Installation & Setup Guide

## Prerequisites
- **Python**: 3.9+ (tested on Python 3.9.13)
- **Node.js**: 18+ / 20+ / 24+ and **npm**
- **MongoDB Atlas** cluster URI (free tier M0 supported), or local MongoDB (optional local `mongomock` fallback is enabled for zero-credential dev via `ALLOW_LOCAL_DB_FALLBACK=true`)
- **Google Gemini API key** (primary LLM) or **OpenAI API key** (optional alternative)

## 1. Environment Configuration
Copy `.env.example` to `.env` in the project root:
```powershell
Copy-Item .env.example .env
```
Populate the variables in `.env`:
- `MONGODB_URI`: Your MongoDB Atlas connection string (`mongodb+srv://...`). Ensure your local machine's public IP is added to **MongoDB Atlas -> Network Access -> IP Access List**. Leave empty with `ALLOW_LOCAL_DB_FALLBACK=true` only for local zero-credential `mongomock` testing.
- `JWT_SECRET`: A strong random secret string.
- `GEMINI_API_KEY`: Your Google AI Studio Gemini API key.
- `GEMINI_MODEL`: `gemini-4-hydrogen`
- `GEMINI_FALLBACK_MODELS`: `gemini-3.8-flash,gemini-3.5-flash-lite`
- `GEMINI_THINKING_LEVEL`: `low` (separate generation setting, not appended to the model ID)
- `AI_PROVIDER`: `gemini` (or `openai` with `OPENAI_API_KEY`).

Run the Gemini diagnostic script to verify live connectivity:
```powershell
cd backend
.\.venv\Scripts\python.exe scripts/check_gemini.py
```

## 2. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
The API will be available at `http://127.0.0.1:8000` (Swagger docs at `/docs`).

## 3. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
The frontend dev server runs at `http://localhost:5173` and proxies `/api` requests to `http://127.0.0.1:8000`.

## 4. Production Build & Free-Tier Deployment Notes
- **Frontend (Vercel)**: Deploy `frontend/` using `frontend/vercel.json` SPA rewrites and set `VITE_API_URL` to your Render backend URL.
- **Backend (Render)**: Deploy using `render.yaml`. Note that Render's free tier uses an ephemeral filesystem — configure `STORAGE_BACKEND=s3` (e.g., Cloudflare R2 / Backblaze B2 / AWS S3) for persistent PDF storage, and plan external/managed vector storage or re-indexing from S3 on restart since local ChromaDB files on ephemeral disks do not persist across container restarts.
