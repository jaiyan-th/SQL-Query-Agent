import base64
import hashlib
import sqlite3
import tempfile
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from .config import BASE, DB_URL, TIMEOUT_SECONDS

_engine_lock = Lock()
MAX_SQLITE_BYTES = 25 * 1024 * 1024
IDLE_DISCONNECT_SECONDS = 30 * 60
MAX_USER_ENGINES = 64
_last_activity = monotonic()
_user_connected = False
_active_owner: ContextVar[str | None] = ContextVar("db_active_owner", default=None)
_user_engines: OrderedDict[str, dict] = OrderedDict()


def make_engine(address, owner: str | None = None):
    url = make_url(address)
    dialect = url.get_backend_name()
    if dialect == "sqlite":
        if not url.database or url.database == ":memory:":
            raise ValueError("Configure a file-backed SQLite database.")
        raw_path = Path(url.database)
        resolved = raw_path.resolve() if raw_path.is_absolute() else (BASE / raw_path).resolve()
        if not resolved.is_file():
            raise ValueError(f"SQLite file not found: {resolved.name}")
        uri = resolved.as_uri() + "?mode=ro"

        def connect():
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False, timeout=TIMEOUT_SECONDS)
            conn.execute("PRAGMA query_only=ON")
            return conn

        return create_engine("sqlite://", creator=connect, poolclass=NullPool)
    if dialect not in {"postgresql", "mysql"}:
        raise ValueError("DB_URL must use SQLite, PostgreSQL, or MySQL.")
    connect_args = {"connect_timeout": max(TIMEOUT_SECONDS, 15)}
    if url.drivername in {"postgresql", "postgres"}:
        url = url.set(drivername="postgresql+psycopg2")
    elif url.drivername == "mysql":
        url = url.set(drivername="mysql+pymysql")
    if dialect == "postgresql":
        app_name = f"sql-agent:{owner}" if owner else "sql-agent"
        connect_args["application_name"] = app_name[:63]
        if url.host and url.host not in {"localhost", "127.0.0.1", "::1"} and "sslmode" not in url.query:
            url = url.update_query_dict({"sslmode": "require"})
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


try:
    engine = make_engine(DB_URL)
    _current_url = DB_URL
except Exception:
    engine = None
    _current_url = ""


def _describe_url(address: str) -> dict:
    url = make_url(address)
    dialect = url.get_backend_name()
    if dialect == "sqlite":
        name = Path(url.database or "database.sqlite").name
        return {"dialect": "sqlite", "label": name}
    host = url.host or "localhost"
    port = f":{url.port}" if url.port else ""
    db_name = url.database or ""
    return {"dialect": dialect, "label": f"{host}{port}/{db_name}"}


@contextmanager
def user_context(owner: str | None):
    norm = owner.strip().lower() if owner else None
    token = _active_owner.set(norm)
    try:
        yield
    finally:
        _active_owner.reset(token)


def _expire_if_idle():
    global engine, _current_url, _user_connected
    owner = _active_owner.get()
    now = monotonic()
    disposed = []
    with _engine_lock:
        if owner:
            entry = _user_engines.get(owner)
            if entry and entry["engine"] is not None and (now - entry["last_activity"]) > IDLE_DISCONNECT_SECONDS:
                disposed.append(entry["engine"])
                _user_engines[owner] = {"engine": None, "url": "", "last_activity": now}
        elif engine is not None and _user_connected and (now - _last_activity) > IDLE_DISCONNECT_SECONDS:
            disposed.append(engine)
            engine = None
            _current_url = ""
            _user_connected = False
    for prev in disposed:
        prev.dispose()


def get_current_url() -> str:
    owner = _active_owner.get()
    with _engine_lock:
        if owner and owner in _user_engines:
            return _user_engines[owner]["url"]
        return _current_url


def current_db_info() -> dict:
    _expire_if_idle()
    owner = _active_owner.get()
    with _engine_lock:
        if owner and owner in _user_engines:
            entry = _user_engines[owner]
            if entry["engine"] is None:
                return {"connected": False, "dialect": "", "label": "Disconnected"}
            desc = _describe_url(entry["url"])
            return {**desc, "connected": True}
        if engine is None:
            return {"connected": False, "dialect": "", "label": "Disconnected"}
        if _current_url:
            desc = _describe_url(_current_url)
        else:
            dialect = getattr(engine.dialect, "name", "sqlite")
            desc = {"dialect": dialect, "label": getattr(engine.url, "database", "") or "connected"}
        return {**desc, "connected": True}


def disconnect_engine() -> dict:
    global engine, _current_url, _user_connected
    owner = _active_owner.get()
    previous = None
    with _engine_lock:
        if owner:
            entry = _user_engines.get(owner)
            if entry and entry["engine"] is not None:
                previous = entry["engine"]
            _user_engines[owner] = {"engine": None, "url": "", "last_activity": monotonic()}
            _user_engines.move_to_end(owner)
        else:
            previous = engine
            engine = None
            _current_url = ""
            _user_connected = False
    if previous is not None:
        previous.dispose()
    return {"connected": False, "dialect": "", "label": "Disconnected"}


def disconnect_owner(owner: str | None) -> None:
    if not owner:
        return
    norm = owner.strip().lower()
    with _engine_lock:
        entry = _user_engines.pop(norm, None)
    if entry and entry["engine"] is not None:
        entry["engine"].dispose()


def _verify_read_connection(target_engine):
    with target_engine.connect() as conn:
        dialect = conn.dialect.name
        if dialect == "postgresql":
            conn.exec_driver_sql("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        elif dialect == "mysql":
            conn.exec_driver_sql("SET SESSION TRANSACTION READ ONLY")
            conn.exec_driver_sql("START TRANSACTION READ ONLY")
        conn.exec_driver_sql("SELECT 1").scalar_one()
        conn.rollback()


def switch_engine(address: str) -> dict:
    global engine, _current_url, _last_activity, _user_connected
    clean_addr = address.strip()
    owner = _active_owner.get()
    candidate = make_engine(clean_addr, owner=owner)
    try:
        _verify_read_connection(candidate)
    except Exception:
        candidate.dispose()
        raise
    owner = _active_owner.get()
    disposed = []
    with _engine_lock:
        if owner:
            old = _user_engines.pop(owner, None)
            if old and old["engine"] is not None:
                disposed.append(old["engine"])
            _user_engines[owner] = {
                "engine": candidate,
                "url": clean_addr,
                "last_activity": monotonic(),
            }
            while len(_user_engines) > MAX_USER_ENGINES:
                _, evicted = _user_engines.popitem(last=False)
                if evicted["engine"] is not None:
                    disposed.append(evicted["engine"])
        else:
            if engine is not None:
                disposed.append(engine)
            engine = candidate
            _current_url = clean_addr
            _last_activity = monotonic()
            _user_connected = True
    for prev in disposed:
        if prev is not None:
            prev.dispose()
    return _describe_url(clean_addr)


def save_uploaded_sqlite(filename: str, data_base64: str) -> dict:
    try:
        raw = base64.b64decode(data_base64, validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64 file payload.") from exc
    if len(raw) > MAX_SQLITE_BYTES:
        raise ValueError("SQLite file must be 25 MB or smaller.")
    if not raw.startswith(b"SQLite format 3\x00"):
        raise ValueError("Uploaded file is not a valid SQLite 3 database.")
    safe_name = Path(filename or "uploaded.sqlite").name
    safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in safe_name) or "uploaded.sqlite"
    owner = _active_owner.get()
    owner_dir = hashlib.sha256(owner.encode()).hexdigest()[:12] if owner else uuid4().hex[:12]
    upload_dir = Path(tempfile.gettempdir()) / "sql_query_agent_uploads" / owner_dir
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = upload_dir / safe_name
    target.write_bytes(raw)
    return switch_engine("sqlite:///" + target.as_posix())


@contextmanager
def read_connection():
    global _last_activity
    _expire_if_idle()
    owner = _active_owner.get()
    with _engine_lock:
        if owner and owner in _user_engines:
            entry = _user_engines[owner]
            active = entry["engine"]
            if active is not None:
                entry["last_activity"] = monotonic()
                _user_engines.move_to_end(owner)
        else:
            active = engine
            if active is not None:
                _last_activity = monotonic()
    if active is None:
        raise ValueError("No database connected. Connect a database first.")
    with active.connect() as conn:
        dialect = conn.dialect.name
        if dialect == "sqlite":
            driver_conn = conn.connection.driver_connection
            deadline = monotonic() + TIMEOUT_SECONDS
            driver_conn.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
        elif dialect == "postgresql":
            conn.exec_driver_sql("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            conn.exec_driver_sql(f"SET LOCAL statement_timeout = {max(TIMEOUT_SECONDS, 15) * 1000}")
        else:
            conn.exec_driver_sql(f"SET SESSION MAX_EXECUTION_TIME={max(TIMEOUT_SECONDS, 15) * 1000}")
            conn.exec_driver_sql("SET SESSION TRANSACTION READ ONLY")
            conn.exec_driver_sql("START TRANSACTION READ ONLY")
        try:
            yield conn
        finally:
            if dialect == "sqlite":
                driver_conn.set_progress_handler(None, 0)
            conn.rollback()
