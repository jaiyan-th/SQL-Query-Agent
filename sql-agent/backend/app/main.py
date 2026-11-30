from threading import BoundedSemaphore

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from . import agent, auth, config, db, tools
from .config import BASE, FRONTEND_ORIGINS

app = FastAPI(title="SQL Query Agent", openapi_url=None if config.APP_ENV == "production" else "/openapi.json")
chat_slots = BoundedSemaphore(4)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(CORSMiddleware, allow_origins=FRONTEND_ORIGINS, allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type", "Authorization"])


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Session(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)


class Attachment(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(default="application/octet-stream", max_length=120)
    kind: str = Field(pattern="^(image|file)$")
    data_url: str | None = None
    text_content: str | None = None


class Question(Session):
    message: str = Field(default="", max_length=4000)
    attachments: list[Attachment] = Field(default_factory=list, max_length=5)


class DbConnectRequest(BaseModel):
    db_url: str = Field(min_length=5, max_length=2000)
    password: str | None = Field(default=None, max_length=512)
    verify_password: str | None = Field(default=None, max_length=512)


class DbReconnectRequest(BaseModel):
    password: str | None = Field(default=None, max_length=512)


class DbUploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    data_base64: str = Field(min_length=1)


def _apply_db_password(raw_url: str, password: str | None) -> str:
    clean = (raw_url or "").strip()
    url = make_url(clean)
    if url.get_backend_name() in {"postgresql", "mysql"}:
        if not password or password == "PASSWORD":
            raise ValueError("Enter your database password to connect.")
        # If URL already contains a real DB password (e.g. Neon/Supabase full URI), keep it for DB auth;
        # otherwise inject the entered password as the DB password.
        if not url.password or url.password == "PASSWORD":
            url = url.set(password=password)
        return url.render_as_string(hide_password=False)
    return clean


@app.post("/api/auth/signup")
def signup(request: SignupRequest):
    try:
        return auth.signup(request.name, request.email, request.password)
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        print(f"Signup DB error: {type(exc).__name__}: {str(exc).splitlines()[0][:200]}", flush=True)
        raise HTTPException(503, "Database unavailable. Please try again shortly.") from exc


@app.post("/api/auth/login")
def login(request: LoginRequest):
    try:
        return auth.login(request.email, request.password)
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        print(f"Login DB error: {type(exc).__name__}: {str(exc).splitlines()[0][:200]}", flush=True)
        raise HTTPException(503, "Database unavailable. Please try again shortly.") from exc


@app.get("/api/auth/me")
def me(user: dict = Depends(auth.require_user)):
    return {"user": user}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/ready")
def ready():
    if not config.GROQ_API_KEY:
        raise HTTPException(503, "Model provider is not configured.")
    info = db.current_db_info()
    if info.get("connected"):
        try:
            with db.read_connection() as conn:
                conn.exec_driver_sql("SELECT 1").scalar_one()
        except (SQLAlchemyError, ValueError) as exc:
            if info.get("dialect") == "sqlite":
                raise HTTPException(503, "Database unavailable.") from exc
    return {"status": "ready"}


@app.get("/api/schema")
def get_schema(user: dict = Depends(auth.require_user)):
    with db.user_context(user["email"]):
        info = db.current_db_info()
        if not info.get("connected"):
            return {"tables": [], "db": info}
        try:
            return {"tables": tools.schema(), "db": info}
        except SQLAlchemyError:
            raise HTTPException(503, "Database unavailable. Check DB_URL or run the SQLite seed script.")


@app.get("/api/db")
def get_db_info(user: dict = Depends(auth.require_user)):
    with db.user_context(user["email"]):
        return {"db": db.current_db_info()}


@app.post("/api/db/connect")
def connect_db(request: DbConnectRequest, user: dict = Depends(auth.require_user)):
    with db.user_context(user["email"]):
        try:
            url_obj = make_url(request.db_url.strip())
            if url_obj.get_backend_name() in {"postgresql", "mysql"}:
                if request.verify_password is not None and request.password != request.verify_password:
                    raise ValueError("Database passwords do not match.")
            target_url = _apply_db_password(request.db_url, request.password)
            info = db.switch_engine(target_url)
            full_info = {**info, "connected": True}
            tables = tools.schema()
            auth.save_database_history(
                user["id"],
                full_info["dialect"],
                full_info["label"],
                db_url=target_url,
                is_default=False,
                db_password=request.password,
            )
            return {"status": "connected", "db": full_info, "tables": tables, "history": auth.list_database_history(user["id"])}
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except SQLAlchemyError as exc:
            raise HTTPException(400, f"Could not connect to database: {str(exc).splitlines()[0][:200]}")
        except Exception as exc:
            raise HTTPException(400, f"Could not connect to database: {str(exc).splitlines()[0][:200]}")


@app.post("/api/db/upload")
def upload_db(request: DbUploadRequest, user: dict = Depends(auth.require_user)):
    with db.user_context(user["email"]):
        try:
            info = db.save_uploaded_sqlite(request.filename, request.data_base64)
            full_info = {**info, "connected": True}
            tables = tools.schema()
            auth.save_database_history(user["id"], full_info["dialect"], full_info["label"], db_url=db.get_current_url(), is_default=False)
            return {"status": "connected", "db": full_info, "tables": tables, "history": auth.list_database_history(user["id"])}
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except SQLAlchemyError as exc:
            raise HTTPException(400, f"Could not open SQLite database: {str(exc).splitlines()[0][:200]}")
        except Exception as exc:
            raise HTTPException(400, f"Could not open SQLite database: {str(exc).splitlines()[0][:200]}")


@app.post("/api/db/reset")
def reset_db(user: dict = Depends(auth.require_user)):
    with db.user_context(user["email"]):
        try:
            info = db.switch_engine(config.DB_URL)
            full_info = {**info, "connected": True}
            tables = tools.schema()
            auth.save_database_history(user["id"], full_info["dialect"], full_info["label"], db_url="", is_default=True)
            return {"status": "connected", "db": full_info, "tables": tables, "history": auth.list_database_history(user["id"])}
        except Exception as exc:
            raise HTTPException(500, f"Could not restore default database: {str(exc).splitlines()[0][:200]}")


@app.post("/api/db/disconnect")
def disconnect_db(user: dict = Depends(auth.require_user)):
    with db.user_context(user["email"]):
        info = db.disconnect_engine()
        return {"status": "disconnected", "db": info, "tables": []}


@app.get("/api/db/history")
def get_db_history(user: dict = Depends(auth.require_user)):
    return {"history": auth.list_database_history(user["id"])}


@app.post("/api/db/reconnect/{item_id}")
def reconnect_saved_db(item_id: int, request: DbReconnectRequest | None = None, user: dict = Depends(auth.require_user)):
    saved = auth.get_saved_database(user["id"], item_id)
    if not saved:
        raise HTTPException(404, "Saved database not found.")
    with db.user_context(user["email"]):
        try:
            pw = request.password if request else None
            if saved["is_default"]:
                target_url = config.DB_URL
            else:
                target_url = _apply_db_password(saved["db_url"], pw)
                if saved["dialect"] in {"postgresql", "mysql"} and not auth.verify_saved_db_password(saved, pw or ""):
                    raise ValueError("Incorrect database password for this saved connection.")
            info = db.switch_engine(target_url)
            full_info = {**info, "connected": True}
            tables = tools.schema()
            auth.save_database_history(
                user["id"],
                full_info["dialect"],
                full_info["label"],
                db_url=saved["db_url"],
                is_default=bool(saved["is_default"]),
                db_password=pw if (not saved.get("password_hash") and pw) else None,
            )
            return {"status": "connected", "db": full_info, "tables": tables, "history": auth.list_database_history(user["id"])}
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except Exception as exc:
            raise HTTPException(400, f"Could not reconnect database: {str(exc).splitlines()[0][:200]}")


@app.post("/api/db/history/{item_id}/delete")
def delete_db_history_item(item_id: int, user: dict = Depends(auth.require_user)):
    auth.delete_database_history(user["id"], item_id)
    return {"history": auth.list_database_history(user["id"])}


@app.post("/api/chat")
def chat(request: Question, user: dict = Depends(auth.require_user)):
    message = request.message.strip()
    attachments = [a.model_dump() for a in request.attachments]
    if not message and not attachments:
        raise HTTPException(422, "Enter a question or attach a file/image.")
    if not chat_slots.acquire(blocking=False):
        raise HTTPException(429, "The workspace is busy. Try again shortly.", headers={"Retry-After": "3"})
    scoped_session = f"{user['id']}:{user['email']}:{request.session_id}"
    try:
        with db.user_context(user["email"]):
            return agent.chat(scoped_session, message, attachments)
    except agent.AgentError as exc:
        raise HTTPException(exc.code, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable. Check DB_URL or run the SQLite seed script.")
    except Exception as exc:
        raise HTTPException(500, f"Could not process query: {str(exc).splitlines()[0][:180]}")
    finally:
        chat_slots.release()


@app.post("/api/reset")
def reset(request: Session, user: dict = Depends(auth.require_user)):
    agent.reset(f"{user['id']}:{user['email']}:{request.session_id}")
    return {"status": "cleared"}


static_dir = BASE / "static"
if not static_dir.is_dir():
    static_dir = BASE.parent / "frontend" / "dist"
if static_dir.is_dir():
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
