# Romantic Proposal Website (Python + React)

A small full-stack website designed for a unique romantic proposal, including a heartfelt apology for recent fights.

## Project Structure

- `backend/` - FastAPI API for proposal content and response saving
- `frontend/` - React (Vite) client with romantic UI

## Features

- Animated romantic landing page with floating hearts
- Proposal + apology message from backend API
- Memory capsule interaction to reveal rotating love notes
- Buttons to send a response (`yes` / `need time`) to backend
- Saved responses in Postgres (Supabase) with SQLite fallback for local dev

## Quick Start

### 1) Backend setup

```powershell
cd C:\Users\ARORAR\Desktop\PersonalProject\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app:app --reload
```

Backend runs on `http://127.0.0.1:8000`.

### 1.1) Enable email notifications for `yes` responses

Copy the example env file and set real SMTP values:

```powershell
cd C:\Users\ARORAR\Desktop\PersonalProject\backend
Copy-Item .env.example .env
notepad .env
```

Then restart backend. The API will auto-load values from `backend/.env` and send email to `itsrajatarora@gmail.com` when response is `yes`.

### 1.2) Response storage database

For free deployment, use Supabase Postgres and set `DATABASE_URL`.

- Production/free hosting: `DATABASE_URL=postgresql://...` (Supabase)
- Local fallback (if `DATABASE_URL` is empty): `RESPONSE_DB=responses.db`

### 1.3) Free deployment (recommended)

- Frontend: Netlify or Vercel (free)
- Backend: Render Web Service (free)
- Database: Supabase Postgres (free)

Required backend env vars on Render:

- `DATABASE_URL` (from Supabase)
- `PROPOSAL_NOTIFY_TO`
- `RESEND_API_KEY` and `RESEND_FROM` (recommended), or SMTP vars

Required frontend env var:

- `VITE_API_BASE=https://<your-backend>.onrender.com`

### 2) Frontend setup

Open a new terminal:

```powershell
cd C:\Users\ARORAR\Desktop\PersonalProject\frontend
npm install
npm run dev
```

Frontend runs on `http://127.0.0.1:5173`.

## Run Tests

```powershell
cd C:\Users\ARORAR\Desktop\PersonalProject\backend
.\.venv\Scripts\Activate.ps1
pytest
```

## Personalization Tips

- Edit proposal text in `backend/app.py` (`/api/proposal` response).
- Add your own memories to the `memories` list.
- Customize colors/animation in `frontend/src/styles.css`.

