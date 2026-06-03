import os
import sys
import uuid
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import logging
from fastapi import FastAPI, File, HTTPException, UploadFile, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import db
from app.auth import hash_password, verify_password, create_token, verify_token
from app.models import AskRequest, ChatCreateRequest, ChatRenameRequest, SignupRequest, LoginRequest
from app.rag import RAGService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_LLM_MODEL = os.getenv("OLLAMA_LLM_MODEL", "qwen2.5:1.5b-instruct")
OLLAMA_FALLBACK_LLM_MODEL = os.getenv("OLLAMA_FALLBACK_LLM_MODEL", "phi3:mini")
OLLAMA_EMBEDDING_MODEL = os.getenv("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text")

UPLOAD_DIR = Path("data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
SUPPORTED_EXTENSIONS = {
    ".pdf", ".txt", ".md", ".csv", ".json", ".html", ".htm", ".docx", ".rtf",
}


def validate_environment() -> None:
    if sys.version_info < (3, 11):
        raise RuntimeError(
            f"Python 3.11 or newer is required. Current version: {sys.version.split()[0]}"
        )
    sqlite_version = tuple(int(x) for x in sqlite3.sqlite_version.split("."))
    if sqlite_version < (3, 35, 0):
        raise RuntimeError(
            f"SQLite 3.35.0 or newer required. Current: {sqlite3.sqlite_version}"
        )


app = FastAPI(title="InfoBot – Research Paper AI Chatbot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")

rag_service = RAGService(
    ollama_base_url=OLLAMA_BASE_URL,
    llm_model=OLLAMA_LLM_MODEL,
    embedding_model=OLLAMA_EMBEDDING_MODEL,
    fallback_llm_model=OLLAMA_FALLBACK_LLM_MODEL,
)


# ── Auth helpers ──────────────────────────────────────────────────────────

def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    """Dependency: validates Bearer token and returns user dict."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = authorization[len("Bearer "):]
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = db.get_user_by_id(payload["sub"])
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def assert_chat_owner(chat_id: str, user_id: str) -> None:
    owner = db.get_chat_owner(chat_id)
    if owner is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    if owner != user_id:
        raise HTTPException(status_code=403, detail="Access denied")


# ── Lifecycle ─────────────────────────────────────────────────────────────

@app.on_event("startup")
def startup_event() -> None:
    validate_environment()
    db.init_db()


# ── Static / UI ───────────────────────────────────────────────────────────

@app.get("/")
def serve_ui() -> FileResponse:
    return FileResponse("static/index.html")


# ── Auth endpoints ────────────────────────────────────────────────────────

@app.post("/api/auth/signup")
def signup(payload: SignupRequest):
    username = payload.username.strip()
    email = payload.email.strip().lower()
    password = payload.password

    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Invalid email address")

    if db.get_user_by_username(username):
        raise HTTPException(status_code=409, detail="Username already taken")
    if db.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="Email already registered")

    user_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    password_hash = hash_password(password)
    db.create_user(user_id=user_id, username=username, email=email, password_hash=password_hash, created_at=now)

    token = create_token(user_id, username)
    return {"token": token, "user": {"id": user_id, "username": username, "email": email}}


@app.post("/api/auth/login")
def login(payload: LoginRequest):
    identifier = payload.username.strip()
    password = payload.password

    # Allow login with username or email
    user = db.get_user_by_username(identifier) or db.get_user_by_email(identifier.lower())
    if not user or not verify_password(password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")

    token = create_token(user["id"], user["username"])
    return {"token": token, "user": {"id": user["id"], "username": user["username"], "email": user["email"]}}


@app.get("/api/auth/me")
def me(current_user: dict = Depends(get_current_user)):
    return {"id": current_user["id"], "username": current_user["username"], "email": current_user["email"]}


# ── Chat endpoints ────────────────────────────────────────────────────────

@app.post("/api/chats")
def create_chat(payload: ChatCreateRequest, current_user: dict = Depends(get_current_user)):
    chat_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    title = payload.title.strip() or "New Research Chat"
    db.create_chat(chat_id=chat_id, user_id=current_user["id"], title=title, created_at=now)
    return {"chat_id": chat_id, "title": title, "created_at": now}


@app.patch("/api/chats/{chat_id}")
def rename_chat(chat_id: str, payload: ChatRenameRequest, current_user: dict = Depends(get_current_user)):
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title cannot be empty")
    assert_chat_owner(chat_id, current_user["id"])
    db.update_chat_title(chat_id, title)
    return {"chat_id": chat_id, "title": title}


@app.get("/api/chats")
def get_chats(current_user: dict = Depends(get_current_user)):
    return {"items": db.list_chats(current_user["id"])}


@app.delete("/api/chats/{chat_id}")
def delete_chat(chat_id: str, current_user: dict = Depends(get_current_user)):
    assert_chat_owner(chat_id, current_user["id"])
    db.delete_chat(chat_id)
    return {"deleted": True, "chat_id": chat_id}


@app.delete("/api/chats/{chat_id}/messages")
def clear_chat_messages(chat_id: str, current_user: dict = Depends(get_current_user)):
    assert_chat_owner(chat_id, current_user["id"])
    db.delete_chat_messages(chat_id)
    return {"deleted": True, "chat_id": chat_id}


@app.get("/api/chats/{chat_id}")
def get_chat(chat_id: str, current_user: dict = Depends(get_current_user)):
    assert_chat_owner(chat_id, current_user["id"])
    chats = db.list_chats(current_user["id"])
    chat = next((c for c in chats if c["id"] == chat_id), None)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    return {
        "chat": chat,
        "papers": db.list_papers(chat_id),
        "messages": db.list_messages(chat_id),
    }


@app.post("/api/chats/{chat_id}/upload")
async def upload_document(chat_id: str, file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    original_name = Path(file.filename).name
    suffix = Path(original_name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{suffix}'. Supported: {supported}")

    assert_chat_owner(chat_id, current_user["id"])

    paper_id = str(uuid.uuid4())
    safe_base = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(original_name).stem).strip() or "uploaded"
    safe_name = f"{paper_id}_{safe_base}{suffix}"
    save_path = UPLOAD_DIR / safe_name

    with save_path.open("wb") as f:
        f.write(await file.read())

    try:
        chunk_count = rag_service.index_document(
            chat_id=chat_id, file_path=str(save_path), original_filename=original_name,
        )
    except ValueError as exc:
        if save_path.exists():
            save_path.unlink()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        if save_path.exists():
            save_path.unlink()
        raise HTTPException(status_code=400, detail=f"Could not process '{original_name}': {type(exc).__name__}: {exc}") from exc

    db.add_paper(
        paper_id=paper_id, chat_id=chat_id, filename=original_name,
        uploaded_at=datetime.now(timezone.utc).isoformat(),
    )
    return {"paper_id": paper_id, "filename": original_name, "indexed_chunks": chunk_count}


@app.delete("/api/chats/{chat_id}/papers/{paper_id}")
def delete_paper(chat_id: str, paper_id: str, current_user: dict = Depends(get_current_user)):
    assert_chat_owner(chat_id, current_user["id"])

    paper = db.get_paper(paper_id)
    if not paper or paper["chat_id"] != chat_id:
        raise HTTPException(status_code=404, detail="Paper not found")

    try:
        rag_service.delete_document(chat_id=chat_id, filename=paper["filename"])
    except Exception as exc:
        logger.warning("Could not remove from vector store: %s", exc)

    deleted_files = []
    for path in UPLOAD_DIR.glob(f"{paper_id}_*"):
        try:
            path.unlink()
            deleted_files.append(str(path))
        except Exception as exc:
            logger.warning("Failed to delete file %s: %s", path, exc)

    db.delete_paper(paper_id)
    return {"deleted": True, "paper_id": paper_id, "deleted_files": deleted_files}


@app.post("/api/chats/{chat_id}/ask")
def ask(chat_id: str, payload: AskRequest, current_user: dict = Depends(get_current_user)):
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    assert_chat_owner(chat_id, current_user["id"])

    papers = db.list_papers(chat_id)
    if not papers:
        raise HTTPException(status_code=400, detail="Please upload at least one document first")

    history = db.list_messages(chat_id)

    user_message_id = str(uuid.uuid4())
    ai_message_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    db.add_message(message_id=user_message_id, chat_id=chat_id, role="user", content=question, created_at=now)

    if len(history) == 0:
        try:
            q = question.lower()

            if "summary" in q or "summarize" in q:
                title = "Paper Summary"

            elif "what is rag" in q:
                title = "RAG Overview"

            elif "decoding" in q:
                title = "RAG Decoding"

            elif "types" in q:
                title = "RAG Types"

            elif "compare" in q:
                title = "Model Comparison"

            elif "goal" in q:
                title = "Research Goal"

            else:
                title = " ".join(question.split()[:4]).title()

            db.update_chat_title(
                chat_id=chat_id,
                title=title[:40]
            )

        except Exception:
            db.update_chat_title(
                chat_id=chat_id,
                title="New Chat"
            )
    answer = rag_service.ask(chat_id=chat_id, question=question, history=history)

    db.add_message(
        message_id=ai_message_id, chat_id=chat_id, role="assistant", content=answer,
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    return {"question": question, "answer": answer}