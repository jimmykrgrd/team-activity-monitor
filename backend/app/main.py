"""FastAPI application entry point."""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from team_activity_monitor.config import load_settings
from team_activity_monitor.logging_config import configure_logging
from team_activity_monitor.response_generator import verify_openai_connection
from team_activity_monitor.service import (
    ConversationContext,
    conversation_context_from_json,
    conversation_context_to_json,
    create_question_service,
)

from .auth import authenticate_user, create_access_token, register_user
from .database import get_db, init_db
from .deps import get_current_user, get_optional_user
from .rate_limit import check_rate_limit
from .message_metadata import message_to_out, metadata_json_for_suggestions
from .models import Conversation, Message, User
from .schemas import (
    AskRequest,
    ConversationOut,
    HealthResponse,
    MessageOut,
    TokenResponse,
    UserLogin,
    UserOut,
    UserRegister,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"

logger = logging.getLogger(__name__)

_service = None


def get_question_service():
    global _service
    if _service is None:
        _service = create_question_service()
    return _service


def reset_question_service() -> None:
    """Reset singleton — used in tests."""
    global _service
    _service = None


def create_fastapi_app() -> FastAPI:
    configure_logging()
    settings = load_settings()
    init_db()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc = get_question_service()
        logger.info(
            "Startup │ Jira=%s │ Bitbucket workspace=%s │ OpenAI model=%s",
            settings.jira_base_url,
            settings.bitbucket_workspace,
            settings.openai_model,
        )
        yield

    app = FastAPI(title="Team Activity Monitor", version="2.1.0", lifespan=lifespan)

    origins = settings.cors_origins
    if settings.app_env == "production" and origins == "*":
        raise RuntimeError("Set explicit CORS_ORIGINS in production (wildcard not allowed)")
    if origins == "*":
        allow_origins = ["*"]
        allow_credentials = False
    elif isinstance(origins, list):
        allow_origins = origins
        allow_credentials = True
    else:
        allow_origins = [origins]
        allow_credentials = True

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=allow_credentials,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def _client_key(request: Request) -> str:
        if request.client:
            return request.client.host
        return "unknown"

    @app.middleware("http")
    async def security_and_logging(request: Request, call_next):
        if request.url.path.startswith("/api/ask"):
            if not check_rate_limit(
                _client_key(request),
                limit=settings.api_rate_limit_per_minute,
            ):
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Too many requests. Try again shortly."},
                )
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path.startswith("/api/"):
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.info(
                "HTTP │ %s %s │ client=%s │ status=%d │ %.0fms",
                request.method,
                request.url.path,
                _client_key(request),
                response.status_code,
                elapsed_ms,
            )
        return response

    @app.get("/api/health", response_model=HealthResponse)
    def health():
        return HealthResponse(ok=True)

    @app.post("/api/auth/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
    def register(body: UserRegister, db: Annotated[Session, Depends(get_db)]):
        if not settings.allow_registration:
            raise HTTPException(status_code=403, detail="Registration is disabled")
        existing = db.query(User).filter(User.email == body.email.lower()).first()
        if existing:
            raise HTTPException(status_code=400, detail="Email already registered")
        user = register_user(db, body.email, body.password)
        return user

    @app.post("/api/auth/login", response_model=TokenResponse)
    def login(body: UserLogin, db: Annotated[Session, Depends(get_db)]):
        user = authenticate_user(db, body.email, body.password)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid email or password")
        return TokenResponse(access_token=create_access_token(user.id))

    @app.get("/api/auth/me", response_model=UserOut)
    def me(user: Annotated[User, Depends(get_current_user)]):
        return user

    @app.get("/api/conversations", response_model=list[ConversationOut])
    def list_conversations(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
        rows = (
            db.query(Conversation)
            .filter(Conversation.user_id == user.id)
            .order_by(Conversation.updated_at.desc())
            .limit(50)
            .all()
        )
        return rows

    @app.get("/api/conversations/{conversation_id}/messages", response_model=list[MessageOut])
    def conversation_messages(
        conversation_id: str,
        user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db)],
    ):
        conv = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")
        rows = db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.created_at).all()
        return [message_to_out(m) for m in rows]

    @app.get("/api/verify")
    def verify_tokens(user: Annotated[User | None, Depends(get_optional_user)]):
        if settings.require_auth and user is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        svc = get_question_service()
        logger.info("Verify │ checking Jira, Bitbucket, and OpenAI credentials…")
        jira_result = svc.jira.verify_connection()
        bb_result = svc.bitbucket.verify_connection()
        openai_result = verify_openai_connection(svc.settings)
        logger.info(
            "Verify │ jira_ok=%s │ bitbucket_ok=%s │ openai_ok=%s",
            jira_result.get("ok"),
            bb_result.get("ok"),
            openai_result.get("ok"),
        )
        return {
            "jira": jira_result,
            "bitbucket": bb_result,
            "openai": openai_result,
            "all_ok": bool(jira_result.get("ok")) and bool(bb_result.get("ok")) and bool(openai_result.get("ok")),
        }

    def _resolve_conversation_id(
        db: Session,
        user: User | None,
        conversation_id: str | None,
        question: str,
    ) -> str | None:
        if not user:
            return conversation_id
        if conversation_id:
            conv = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first()
            if conv:
                return conv.id
        conv = Conversation(user_id=user.id, title=question[:80])
        db.add(conv)
        db.commit()
        db.refresh(conv)
        return conv.id

    def _persist_messages(
        db: Session,
        conversation_id: str | None,
        question: str,
        answer: str,
        suggested_questions: list[str] | None = None,
    ) -> None:
        if not conversation_id:
            return
        meta = metadata_json_for_suggestions(suggested_questions)
        db.add(Message(conversation_id=conversation_id, role="user", content=question))
        db.add(
            Message(
                conversation_id=conversation_id,
                role="assistant",
                content=answer,
                metadata_json=meta,
            )
        )
        db.commit()

    def _context_hooks(
        db: Session,
        user: User | None,
    ) -> tuple[Any, Any]:
        if not user:
            return None, None

        def load_context(conversation_id: str) -> ConversationContext | None:
            conv = (
                db.query(Conversation)
                .filter(Conversation.id == conversation_id, Conversation.user_id == user.id)
                .first()
            )
            if not conv or not conv.context_json:
                return None
            return conversation_context_from_json(conv.context_json)

        def save_context(conversation_id: str, ctx: ConversationContext) -> None:
            conv = (
                db.query(Conversation)
                .filter(Conversation.id == conversation_id, Conversation.user_id == user.id)
                .first()
            )
            if not conv:
                return
            conv.context_json = conversation_context_to_json(ctx)
            db.commit()

        return load_context, save_context

    @app.post("/api/ask")
    def ask(
        body: AskRequest,
        db: Annotated[Session, Depends(get_db)],
        user: Annotated[User | None, Depends(get_optional_user)],
    ):
        if settings.require_auth and user is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        question = body.question.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Missing question text.")
        if len(question.encode("utf-8")) > settings.max_body_bytes:
            raise HTTPException(status_code=413, detail="Request body too large")

        conv_id = _resolve_conversation_id(db, user, body.conversation_id, question)
        context_loader, context_saver = _context_hooks(db, user)
        status_code, out = get_question_service().run_question(
            question,
            conversation_id=conv_id,
            context_loader=context_loader,
            context_saver=context_saver,
        )
        if user and conv_id and out.get("answer"):
            _persist_messages(
                db,
                conv_id,
                question,
                out["answer"],
                out.get("suggested_questions"),
            )
            out["conversation_id"] = conv_id
        return JSONResponse(content=out, status_code=status_code)

    @app.post("/api/ask/stream")
    def ask_stream(
        body: AskRequest,
        db: Annotated[Session, Depends(get_db)],
        user: Annotated[User | None, Depends(get_optional_user)],
    ):
        if settings.require_auth and user is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        question = body.question.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Missing question text.")

        conv_id = _resolve_conversation_id(db, user, body.conversation_id, question)
        context_loader, context_saver = _context_hooks(db, user)
        q: queue.Queue[Any] = queue.Queue()
        sentinel = object()

        def emit(stage: str, message: str, meta: dict[str, Any] | None = None) -> None:
            q.put({"type": "progress", "stage": stage, "message": message, "meta": meta or {}})

        def emit_answer_token(token: str) -> None:
            q.put({"type": "answer_token", "token": token})

        def worker() -> None:
            try:
                status_code, out = get_question_service().run_question(
                    question,
                    emit,
                    emit_answer_token,
                    conversation_id=conv_id,
                    context_loader=context_loader,
                    context_saver=context_saver,
                )
                if user and conv_id and out.get("answer"):
                    _persist_messages(
                        db,
                        conv_id,
                        question,
                        out["answer"],
                        out.get("suggested_questions"),
                    )
                    out["conversation_id"] = conv_id
                q.put({"type": "result", "status": status_code, "data": out})
            except Exception:
                logger.exception("Streaming ask worker failed")
                q.put({"type": "result", "status": 500, "data": {"error": "Internal server error while streaming response."}})
            finally:
                q.put(sentinel)

        threading.Thread(target=worker, daemon=True).start()

        def generate():
            while True:
                item = q.get()
                if item is sentinel:
                    break
                yield json.dumps(item) + "\n"

        return StreamingResponse(generate(), media_type="application/x-ndjson")

    if FRONTEND_DIST.exists():
        assets_dir = FRONTEND_DIST / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/")
        def index():
            index_file = FRONTEND_DIST / "index.html"
            if index_file.exists():
                return FileResponse(index_file)
            raise HTTPException(status_code=404, detail="Frontend not built")

        @app.get("/{path:path}")
        def spa_fallback(path: str):
            if path.startswith("api/"):
                raise HTTPException(status_code=404)
            file_path = FRONTEND_DIST / path
            if file_path.is_file():
                return FileResponse(file_path)
            index_file = FRONTEND_DIST / "index.html"
            if index_file.exists():
                return FileResponse(index_file)
            raise HTTPException(status_code=404)
    else:

        @app.get("/")
        def index_not_built():
            raise HTTPException(
                status_code=503,
                detail="Frontend not built. Run: cd frontend && npm install && npm run build",
            )

    return app


_app: FastAPI | None = None


def __getattr__(name: str):
    if name == "app":
        global _app
        if _app is None:
            _app = create_fastapi_app()
        return _app
    raise AttributeError(name)


if __name__ == "__main__":
    import uvicorn

    host = __import__("os").getenv("API_HOST", "127.0.0.1")
    port = int(__import__("os").getenv("API_PORT", "8000"))
    uvicorn.run("app.main:app", host=host, port=port, reload=False)
