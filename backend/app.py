from __future__ import annotations

import logging
import os
import sqlite3
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Optional

import httpx
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="Romantic Proposal API", version="1.0.0")
logger = logging.getLogger(__name__)


def _load_env_file() -> None:
    """Load key=value pairs from backend/.env into process env if not already set."""
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            # Always prefer backend/.env so stale shell vars do not break SMTP delivery.
            os.environ[key] = value


_load_env_file()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ResponsePayload(BaseModel):
    answer: str = Field(..., min_length=2, max_length=50)
    note: Optional[str] = Field(default=None, max_length=10000)
    proposalId: str = Field(..., min_length=3, max_length=120)
    responderEmail: str = Field(..., min_length=6, max_length=320)


def _response_db_path() -> Path:
    configured_path = os.getenv("RESPONSE_DB", "responses.db")
    return Path(configured_path)


def _database_url() -> str:
    return os.getenv("DATABASE_URL", "").strip()


def _response_log_path() -> Path:
    configured_path = os.getenv("RESPONSE_LOG", "responses.txt")
    return Path(configured_path)


def _using_postgres() -> bool:
    return bool(_database_url())


def _get_sqlite_connection() -> sqlite3.Connection:
    db_path = _response_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def _get_postgres_connection() -> psycopg.Connection:
    return psycopg.connect(_database_url())


def _ensure_sqlite_response_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            answer TEXT NOT NULL,
            note TEXT,
            proposal_id TEXT NOT NULL,
            responder_email TEXT NOT NULL,
            timestamp TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_responses_lookup
        ON responses (proposal_id, responder_email, answer)
        """
    )


def _ensure_postgres_response_table(connection: psycopg.Connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS responses (
                id BIGSERIAL PRIMARY KEY,
                answer TEXT NOT NULL,
                note TEXT,
                proposal_id TEXT NOT NULL,
                responder_email TEXT NOT NULL,
                timestamp TIMESTAMPTZ NOT NULL
            )
            """
        )
        # If table was created earlier with timestamp as TEXT, migrate it in-place.
        cursor.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'responses'
                      AND column_name = 'timestamp'
                      AND data_type = 'text'
                ) THEN
                    ALTER TABLE responses
                    ALTER COLUMN timestamp TYPE TIMESTAMPTZ
                    USING timestamp::timestamptz;
                END IF;
            END $$;
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_responses_lookup
            ON responses (proposal_id, responder_email, answer)
            """
        )
    connection.commit()


def _has_yes_response(proposal_id: str, responder_email: str) -> bool:
    if _using_postgres():
        try:
            with _get_postgres_connection() as connection:
                _ensure_postgres_response_table(connection)
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT 1
                        FROM responses
                        WHERE proposal_id = %s AND responder_email = %s AND answer = 'yes'
                        LIMIT 1
                        """,
                        (proposal_id, responder_email),
                    )
                    row = cursor.fetchone()
            return row is not None
        except Exception:
            logger.exception("Postgres lookup failed. Falling back to SQLite.")

    with _get_sqlite_connection() as connection:
        _ensure_sqlite_response_table(connection)
        row = connection.execute(
            """
            SELECT 1
            FROM responses
            WHERE proposal_id = ? AND responder_email = ? AND answer = 'yes'
            LIMIT 1
            """,
            (proposal_id, responder_email),
        ).fetchone()
    return row is not None


def _save_response_record(record: dict[str, Any]) -> None:
    if _using_postgres():
        try:
            with _get_postgres_connection() as connection:
                _ensure_postgres_response_table(connection)
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO responses (answer, note, proposal_id, responder_email, timestamp)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            record["answer"],
                            record.get("note"),
                            record["proposalId"],
                            record["responderEmail"],
                            record["timestamp"],
                        ),
                    )
                connection.commit()
            return
        except Exception:
            logger.exception("Postgres insert failed. Falling back to SQLite.")

    with _get_sqlite_connection() as connection:
        _ensure_sqlite_response_table(connection)
        connection.execute(
            """
            INSERT INTO responses (answer, note, proposal_id, responder_email, timestamp)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                record["answer"],
                record.get("note"),
                record["proposalId"],
                record["responderEmail"],
                record["timestamp"],
            ),
        )


def _append_response_log(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    note = (record.get("note") or "").replace("\n", " ").strip()
    note_value = note if note else "(no note)"
    line = (
        f"[{record['timestamp']}] email={record.get('responderEmail', '(unknown)')} "
        f"| answer={record['answer']} | note={note_value}\n"
    )
    with path.open("a", encoding="utf-8") as file:
        file.write(line)


def _is_smtp_ready() -> bool:
    return bool((os.getenv("SMTP_USER") or "").strip() and (os.getenv("SMTP_PASS") or "").strip())


def _is_resend_ready() -> bool:
    return bool((os.getenv("RESEND_API_KEY") or "").strip())


def _is_email_ready() -> bool:
    return _is_resend_ready() or _is_smtp_ready()


def _email_provider_mode() -> str:
    mode = (os.getenv("EMAIL_PROVIDER", "auto") or "auto").strip().lower()
    if mode in {"auto", "resend", "smtp"}:
        return mode
    return "auto"


def _normalize_email(value: str) -> str:
    email = value.strip().lower()
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    local, domain = email.rsplit("@", 1)
    if not local or "." not in domain:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    return email


def _send_response_email_via_resend(record: dict[str, Any]) -> bool:
    resend_api_key = os.getenv("RESEND_API_KEY")
    if not resend_api_key:
        return False

    recipient = os.getenv("PROPOSAL_NOTIFY_TO", "itsrajatarora@gmail.com")
    from_address = os.getenv("RESEND_FROM") or os.getenv("SMTP_FROM") or "onboarding@resend.dev"
    responder = (record.get("responderEmail") or "").strip().lower()
    text_body = (
        "A new response was submitted on your proposal website.\n\n"
        f"Responder Email: {responder or '(unknown)'}\n"
        f"Answer: {record['answer']}\n"
        f"Note: {record.get('note') or '(no note)'}\n"
        f"Timestamp (UTC): {record['timestamp']}\n"
    )

    payload: dict[str, Any] = {
        "from": from_address,
        "to": [recipient],
        "subject": "New response on proposal website",
        "text": text_body,
    }
    if responder:
        payload["reply_to"] = responder

    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {resend_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
        return True
    except Exception:
        logger.exception("Failed to send response email via Resend")
        return False


def _send_response_email_via_smtp(record: dict[str, Any]) -> bool:
    smtp_user = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_PASS")
    if not smtp_user or not smtp_password:
        logger.info("Email not sent: SMTP_USER/SMTP_PASS not configured")
        return False

    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    recipient = os.getenv("PROPOSAL_NOTIFY_TO", "itsrajatarora@gmail.com")
    sender = os.getenv("SMTP_FROM", smtp_user)
    responder = (record.get("responderEmail") or "").strip().lower()

    message = EmailMessage()
    message["Subject"] = "New response on proposal website"
    message["From"] = sender
    message["To"] = recipient
    if responder:
        message["Reply-To"] = responder
    message.set_content(
        "A new response was submitted on your proposal website.\n\n"
        f"Responder Email: {responder or '(unknown)'}\n"
        f"Answer: {record['answer']}\n"
        f"Note: {record.get('note') or '(no note)'}\n"
        f"Timestamp (UTC): {record['timestamp']}\n"
    )

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            server.starttls()
            server.login(smtp_user, smtp_password)
            server.send_message(message)
        return True
    except Exception:
        logger.exception("Failed to send response email")
        return False


def _send_response_email(record: dict[str, Any]) -> bool:
    # auto: try Resend first, then fallback to SMTP if configured.
    mode = _email_provider_mode()

    if mode == "resend":
        return _send_response_email_via_resend(record)

    if mode == "smtp":
        return _send_response_email_via_smtp(record)

    if _is_resend_ready():
        if _send_response_email_via_resend(record):
            return True
        logger.warning("Resend delivery failed. Trying SMTP fallback.")

    if _is_smtp_ready():
        return _send_response_email_via_smtp(record)

    return False


@app.get("/api/proposal")
def get_proposal() -> dict[str, Any]:
    proposal_id = os.getenv("PROPOSAL_ID", "parvee-proposal-v1")
    return {
        "proposalId": proposal_id,
        "title": "A Little Universe, Just for You ✨",
        "intro": "Out of all the people in this universe, somehow my favorite person turned out to be you sundriii. And if I could choose again, I'd still choose you in every lifetime :)",
        "memories": [
            "Your smile is my favorite notification.",
            "Even normal days feel magical when we talk.",
            "I do not need perfect moments, I just need moments with you.",
            "When we laugh together, everything heavy becomes light.",
        ],
        "photos": [
            {
                "url": "/photos/us1.jpeg",
                "caption": "❤️ A Little Place, A Big Memory ❤️\n \"Some places become special not because of where they are, but because of the memories we create there. This place will always hold a special piece of my heart because it gave me one of my favorite memories with you\"",
            },
            {
                "url": "/photos/us2.jpeg",
                "caption": "❤️ A memory I'll cherish forever ❤️\n \"Among all the pictures we could have taken, this one will always have a special place in my ❤\"",
            },
            {
                "url": "/photos/us3.jpeg",
                "caption": "\"One picture, countless feelings, and a memory I'll always want to keep close\"",
            },
            {
                "url": "/photos/us4.jpeg",
                "caption": "\"One picture, countless feelings, and a memory I'll always want to keep close\"",
            },
        ],
        "promises": [
            "I promise to be someone you can talk to without thinking twice. You don't always have to be happy, sorted or strong around me. You can just be yourself.",
            "I promise to listen to your all the bakwass stories, bakwass se random thoughts and even those conversations that have absolutely absolutely bakwass.",
            "I promise to notice the little things about you, remember the random details you share and make sure you feel heard, not just heard out.",
            "And obviously it's my responsibility to take care of your insecurities and trust issues, I promise i will take care of that with my heart.",
            "I promise to keep falling in love with you in new ways.",
        ],
        # "proposalLine": "Sundriii, there is something my heart has been wanting to ask you... ❤️\nI don't know what the future holds, but I know this: with you, even ordinary days feel a little more beautiful. And honestly, I've started feeling something special for you, something that seems to grow stronger with each passing day. I think I'm falling for you a little more every day.\nWould you let me be someone who makes you smile, stands by you through the chaos, shares some bakwaas with you (and happily listens to yours too 😌), celebrates your little victories, and creates countless beautiful memories with you?\nSo tell me, will you give us a chance to become something truly beautiful? ❤️\n",
        "proposalLine": "There is something my heart has been wanting to ask you... ❤️\n I don\'t know what the future holds, but I know one thing: with you, even the most ordinary days feel a little more beautiful. And somewhere along the way, I\'ve started feeling something special for you, something that seems to grow stronger with every passing day. I think I\'m falling for you a little more every day.\n I don't really know where to begin because there are so many little things I want to tell you, and somehow, words never seem enough when it comes to expressing what you genuinely feel.\n Kabhi socha nahi tha ki kisi se baat karna itne short span mai itna special ho sakta hai. Somewhere between our random conversations, your endless teasing, my overthinking, those late night talks, our temple and gurudrawa visit and just you, me & the road, you slowly became someone I started looking forward to every single day.\n I love how you can be mysterious one moment and adorably annoying the next. How you tease me just to see my reaction, leave me curious with your suspense, and somehow turn even the simplest conversations into memories I cherish.\n But honestly, it\'s not just about these little things. It\'s about how I feel around you. I feel comfortable being myself, sharing my thoughts, and making that extra effort without even having to think twice.\nI once told you that I never really felt the urge to make that extra effort for anyone. But with you, things have been different. You make me want to put in that effort, not because I have to, but because I genuinely want to. And I think that\'s what makes this connection so special to me.\nWould you let me be someone who makes you smile, stands by you through the chaos, shares some bakwaas with you (and happily listens to yours too 😌), makes spontaneous plans, goes on endless drives with you, and turns ordinary moments into beautiful memories?\nI don\'t want to rush into promising you a perfect future. I'd rather build something beautiful with you, one day, one memory, and one little moment at a time.\nI want to be there for your happiest moments, listen to you on your difficult days, celebrate your little victories, share your madness, and remind you that you never have to pretend to be someone else around me.\nAnd if there\'s one thing I\'m certain about, it\'s that I don\'t want to leave this beautiful connection unexplored.\n So, here\'s me putting my heart out there, without any suspense this time.\n I like you. I adore you. And somewhere along the way, you\'ve become someone I can genuinely see myself falling in love with. ❤️ \n Would you give me the chance to make you feel as special as you make me feel? \n Would you let me be your person, your safe place, your favourite notification, your partner in all the little adventures, and the one who gets to annoy you for the rest of our lives?\n \t With all my heart, \n \t Yours, hopefully. ❤️\n",
        "sorryLine": ["Sorry for asking too many questions, especially when you say \"bataungi\". But you have to admit, you make it really difficult to stay patient. 🙈",
                      "Sorry to made you cry, i always want to see you happy, and i will do everything to make you happy. ❤️",
                      "Sorry for keeping you engaged in conversations when you should probably be sleeping irrespective of besides my car seat or in your home. Although, you can't put all the blame on me for your 5 AM bedtime 😜",
                      "Sorry for those moments when I don't know what to say, even when I have so much I want to talk about. Sometimes my mind just needs a little time to catch up with my feelings.",
                      "Sorry if sometimes my words don't convey what I genuinely feel. I may not always find the perfect words, but that doesn't mean the feelings aren't there."],

        "question": "Will you be mine, Sundriii? ❤️",
    }


@app.get("/api/response-status")
def get_response_status(proposalId: str, responderEmail: str) -> dict[str, Any]:
    proposal_id = proposalId.strip()
    if not proposal_id:
        raise HTTPException(status_code=400, detail="proposalId is required")
    responder_email = _normalize_email(responderEmail)

    try:
        yes_locked = _has_yes_response(proposal_id, responder_email)
    except Exception:
        logger.exception("Could not verify response lock status")
        yes_locked = False
    return {"yesLocked": yes_locked}


@app.post("/api/response")
def save_response(payload: ResponsePayload) -> dict[str, str]:
    answer = payload.answer.strip().lower()
    if answer not in {"yes", "need time", "maybe", "no"}:
        raise HTTPException(status_code=400, detail="Use one of: yes, need time, maybe, no")

    proposal_id = payload.proposalId.strip()
    if not proposal_id:
        raise HTTPException(status_code=400, detail="proposalId is required")
    responder_email = _normalize_email(payload.responderEmail)

    try:
        if answer == "yes" and _has_yes_response(proposal_id, responder_email):
            raise HTTPException(status_code=409, detail="Yes, always is already locked for this email.")
    except HTTPException:
        raise
    except Exception:
        logger.exception("Could not verify yes-lock before saving response")

    record = {
        "answer": answer,
        "note": payload.note,
        "proposalId": proposal_id,
        "responderEmail": responder_email,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    try:
        _save_response_record(record)
        _append_response_log(_response_log_path(), record)
    except Exception:
        logger.exception("Could not save response")
        raise HTTPException(status_code=503, detail="Could not save response right now. Please try again.")
    email_status = "not_required"
    if answer == "yes":
        if not _is_email_ready():
            email_status = "not_configured"
        else:
            email_status = "sent" if _send_response_email(record) else "failed"

    if answer != "yes":
        message = "Your response has been recorded with love."
    elif email_status == "sent":
        message = "Your response has been recorded with love."
    elif email_status == "not_configured":
        message = "Your response was saved, but email is not configured yet. Add SMTP credentials in backend/.env."
    else:
        message = "Your response was saved, but email delivery failed."

    return {"status": "saved", "emailStatus": email_status, "message": message}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)

