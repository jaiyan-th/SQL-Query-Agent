import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time
from pathlib import Path
from threading import Lock

from fastapi import Header, HTTPException
from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    and_,
    create_engine,
    delete,
    desc,
    insert,
    inspect,
    select,
    update,
)
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from . import agent, config, db

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
_SECRET = (os.getenv("AUTH_SECRET") or secrets.token_urlsafe(32)).encode()

DEFAULT_AUTH_DB_PATH = Path(tempfile.gettempdir()) / "sql_agent_auth.sqlite"
AUTH_DB_PATH = DEFAULT_AUTH_DB_PATH

_auth_engine = None
_auth_engine_url = None
_auth_engine_lock = Lock()
_migrated_auth_urls: set[str] = set()
_metadata = MetaData()

users_table = Table(
    "users",
    _metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(120), nullable=False),
    Column("email", String(254), nullable=False, unique=True),
    Column("password_hash", String(256), nullable=False),
    Column("created_at", BigInteger, nullable=False),
)

saved_databases_table = Table(
    "saved_databases",
    _metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("dialect", String(32), nullable=False),
    Column("label", String(255), nullable=False),
    Column("db_url", Text, nullable=False, default=""),
    Column("password_hash", String(256), nullable=False, default=""),
    Column("is_default", Integer, nullable=False, default=0),
    Column("last_connected_at", BigInteger, nullable=False),
)


def _resolve_auth_url() -> str:
    target_url = os.getenv("AUTH_DB_URL")
    if not target_url:
        # If test suite patched AUTH_DB_PATH, honor SQLite test database
        if str(AUTH_DB_PATH) != str(DEFAULT_AUTH_DB_PATH):
            target_url = f"sqlite:///{Path(AUTH_DB_PATH).as_posix()}"
        elif config.DB_URL and config.DB_URL.startswith(("postgresql://", "postgres://", "postgresql+psycopg2://")):
            target_url = config.DB_URL
        else:
            target_url = f"sqlite:///{Path(AUTH_DB_PATH).as_posix()}"
    return target_url


def _get_auth_engine(ensure_tables: bool = True):
    global _auth_engine, _auth_engine_url
    target_url = _resolve_auth_url()
    with _auth_engine_lock:
        if _auth_engine is None or _auth_engine_url != target_url:
            url = make_url(target_url)
            if url.drivername in {"postgresql", "postgres"}:
                url = url.set(drivername="postgresql+psycopg2")
                engine = create_engine(url, pool_pre_ping=True)
            elif url.get_backend_name() == "sqlite":
                engine = create_engine(url, poolclass=NullPool)
            else:
                engine = create_engine(url, pool_pre_ping=True)
            previous = _auth_engine
            _auth_engine = engine
            _auth_engine_url = target_url
            if previous is not None:
                previous.dispose()
        engine = _auth_engine

    if ensure_tables:
        with engine.begin() as conn:
            _metadata.create_all(conn, checkfirst=True)
            if target_url not in _migrated_auth_urls:
                inspector = inspect(conn)
                cols = {c["name"] for c in inspector.get_columns("saved_databases")}
                if "password_hash" not in cols:
                    conn.exec_driver_sql("ALTER TABLE saved_databases ADD COLUMN password_hash VARCHAR(256) NOT NULL DEFAULT ''")
                if conn.dialect.name == "postgresql":
                    try:
                        conn.exec_driver_sql("DELETE FROM saved_databases WHERE user_id NOT IN (SELECT id FROM users)")
                        fks = inspector.get_foreign_keys("saved_databases")
                        has_cascade = any(
                            fk.get("referred_table") == "users"
                            and ((fk.get("options") or {}).get("ondelete") or "").upper() == "CASCADE"
                            for fk in fks
                        )
                        if not has_cascade:
                            for fk in fks:
                                if fk.get("referred_table") == "users" and fk.get("name"):
                                    conn.exec_driver_sql(f'ALTER TABLE saved_databases DROP CONSTRAINT IF EXISTS "{fk["name"]}"')
                            conn.exec_driver_sql(
                                "ALTER TABLE saved_databases ADD CONSTRAINT fk_saved_databases_user_id "
                                "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE"
                            )
                    except SQLAlchemyError as exc:
                        print(f"Auth FK migration skipped: {type(exc).__name__}", flush=True)
                _migrated_auth_urls.add(target_url)
    return engine


def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return base64.b64encode(salt).decode() + ":" + base64.b64encode(digest).decode()


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt_b64, digest_b64 = stored.split(":", 1)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
    except Exception:
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return hmac.compare_digest(actual, expected)


def _sign_token(user: dict) -> str:
    payload = {
        "sub": user["id"],
        "name": user["name"],
        "email": user["email"],
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = base64.urlsafe_b64encode(hmac.new(_SECRET, body.encode(), hashlib.sha256).digest()).decode().rstrip("=")
    return f"{body}.{sig}"


def _purge_deleted_user_state(engine, user_id: int, email: str) -> None:
    db.disconnect_owner(email)
    agent.clear_user_sessions(user_id, email)
    try:
        with engine.begin() as conn:
            conn.execute(delete(saved_databases_table).where(saved_databases_table.c.user_id == user_id))
    except SQLAlchemyError:
        pass


def verify_token(token: str) -> dict:
    try:
        body, sig = token.split(".", 1)
        expected_sig = base64.urlsafe_b64encode(hmac.new(_SECRET, body.encode(), hashlib.sha256).digest()).decode().rstrip("=")
        if not hmac.compare_digest(sig, expected_sig):
            raise ValueError("Invalid signature")
        padded = body + "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        user_id = int(payload["sub"])
        email = str(payload["email"]).strip().lower()
    except Exception as exc:
        raise HTTPException(401, "Session expired or invalid. Please sign in again.") from exc

    engine = _get_auth_engine(ensure_tables=False)
    try:
        with engine.connect() as conn:
            row = conn.execute(
                select(
                    users_table.c.id,
                    users_table.c.name,
                    users_table.c.email,
                    users_table.c.created_at,
                ).where(
                    and_(
                        users_table.c.id == user_id,
                        users_table.c.email == email,
                    )
                )
            ).mappings().first()
    except SQLAlchemyError as exc:
        _purge_deleted_user_state(engine, user_id, email)
        raise HTTPException(401, "Session expired or invalid. Please sign in again.") from exc

    if not row:
        _purge_deleted_user_state(engine, user_id, email)
        raise HTTPException(401, "Session expired or invalid. Please sign in again.")

    return {"id": row["id"], "name": row["name"], "email": row["email"], "created_at": row["created_at"]}


def signup(name: str, email: str, password: str) -> dict:
    clean_name = name.strip()
    clean_email = email.strip().lower()
    if len(clean_name) < 2:
        raise HTTPException(422, "Enter your full name (at least 2 characters).")
    if not EMAIL_RE.match(clean_email):
        raise HTTPException(422, "Enter a valid email address.")
    if len(password) < 6:
        raise HTTPException(422, "Password must be at least 6 characters.")
    pw_hash = _hash_password(password)
    engine = _get_auth_engine()
    now = int(time.time())
    try:
        with engine.begin() as conn:
            stmt = insert(users_table).values(
                name=clean_name,
                email=clean_email,
                password_hash=pw_hash,
                created_at=now,
            )
            res = conn.execute(stmt)
            user_id = res.inserted_primary_key[0]
            # Remove any orphaned saved_databases rows if this user_id belonged to a previously deleted account.
            conn.execute(delete(saved_databases_table).where(saved_databases_table.c.user_id == user_id))
            user = {"id": user_id, "name": clean_name, "email": clean_email, "created_at": now}
    except IntegrityError as exc:
        raise HTTPException(409, "An account with this email already exists.") from exc
    return {"token": _sign_token(user), "user": user}


def login(email: str, password: str) -> dict:
    clean_email = email.strip().lower()
    if not EMAIL_RE.match(clean_email) or not password:
        raise HTTPException(422, "Enter your email and password.")
    engine = _get_auth_engine()
    with engine.connect() as conn:
        stmt = select(
            users_table.c.id,
            users_table.c.name,
            users_table.c.email,
            users_table.c.password_hash,
            users_table.c.created_at,
        ).where(users_table.c.email == clean_email)
        row = conn.execute(stmt).mappings().first()
    if not row or not _verify_password(password, row["password_hash"]):
        raise HTTPException(401, "Invalid email or password.")
    user = {"id": row["id"], "name": row["name"], "email": row["email"], "created_at": row["created_at"]}
    return {"token": _sign_token(user), "user": user}


def require_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in to access the SQL workspace.")
    token = authorization.split(" ", 1)[1].strip()
    return verify_token(token)


def sanitize_db_url(db_url: str) -> str:
    clean = (db_url or "").strip()
    if not clean:
        return ""
    try:
        url = make_url(clean)
        if url.get_backend_name() == "sqlite":
            return clean
        sanitized = URL.create(
            drivername=url.drivername,
            username=url.username,
            password=None,
            host=url.host,
            port=url.port,
            database=url.database,
            query=url.query,
        )
        return sanitized.render_as_string(hide_password=False)
    except Exception:
        return ""


def _derive_stream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return bytes(out[:length])


def _encrypt_text(plaintext: str) -> str:
    if not plaintext:
        return ""
    enc_key = hashlib.sha256(b"db-url-enc:" + _SECRET).digest()
    mac_key = hashlib.sha256(b"db-url-mac:" + _SECRET).digest()
    nonce = secrets.token_bytes(16)
    raw = plaintext.encode("utf-8")
    stream = _derive_stream(enc_key, nonce, len(raw))
    cipher = bytes(a ^ b for a, b in zip(raw, stream))
    tag = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
    blob = base64.urlsafe_b64encode(nonce + tag + cipher).decode().rstrip("=")
    return f"enc:v1:{blob}"


def _decrypt_text(stored: str, sanitize: bool = False) -> str:
    if not stored:
        return ""
    if not stored.startswith("enc:v1:"):
        return sanitize_db_url(stored) if sanitize else stored
    try:
        blob = stored[len("enc:v1:"):]
        raw = base64.urlsafe_b64decode(blob + "=" * (-len(blob) % 4))
        nonce, tag, cipher = raw[:16], raw[16:48], raw[48:]
        enc_key = hashlib.sha256(b"db-url-enc:" + _SECRET).digest()
        mac_key = hashlib.sha256(b"db-url-mac:" + _SECRET).digest()
        expected = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            return ""
        stream = _derive_stream(enc_key, nonce, len(cipher))
        plain = bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")
        return sanitize_db_url(plain) if sanitize else plain
    except Exception:
        return ""


def save_database_history(
    user_id: int,
    dialect: str,
    label: str,
    db_url: str = "",
    is_default: bool = False,
    db_password: str | None = None,
) -> None:
    engine = _get_auth_engine()
    now = int(time.time())
    default_flag = 1 if is_default else 0
    clean_url = "" if is_default else (db_url or "").strip()
    stored_url = _encrypt_text(clean_url) if clean_url else ""
    pw_hash = _hash_password(db_password) if (db_password and not is_default) else None
    with engine.begin() as conn:
        existing = conn.execute(
            select(saved_databases_table.c.id).where(
                and_(
                    saved_databases_table.c.user_id == user_id,
                    saved_databases_table.c.dialect == dialect,
                    saved_databases_table.c.label == label,
                    saved_databases_table.c.is_default == default_flag,
                )
            )
        ).first()
        if existing:
            values = {"db_url": stored_url, "last_connected_at": now}
            if pw_hash is not None:
                values["password_hash"] = pw_hash
            conn.execute(
                update(saved_databases_table)
                .where(saved_databases_table.c.id == existing[0])
                .values(**values)
            )
        else:
            conn.execute(
                insert(saved_databases_table).values(
                    user_id=user_id,
                    dialect=dialect,
                    label=label,
                    db_url=stored_url,
                    password_hash=pw_hash or "",
                    is_default=default_flag,
                    last_connected_at=now,
                )
            )


def verify_saved_db_password(saved: dict, password: str) -> bool:
    stored_hash = saved.get("password_hash") or ""
    if not stored_hash:
        return True
    return _verify_password(password, stored_hash)


def list_database_history(user_id: int, limit: int = 10) -> list[dict]:
    engine = _get_auth_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(
                saved_databases_table.c.id,
                saved_databases_table.c.dialect,
                saved_databases_table.c.label,
                saved_databases_table.c.db_url,
                saved_databases_table.c.is_default,
                saved_databases_table.c.last_connected_at,
            )
            .where(saved_databases_table.c.user_id == user_id)
            .order_by(desc(saved_databases_table.c.last_connected_at), desc(saved_databases_table.c.id))
            .limit(limit)
        ).mappings().all()
    items = []
    for r in rows:
        is_def = bool(r["is_default"])
        dialect = r["dialect"]
        items.append(
            {
                "id": r["id"],
                "dialect": dialect,
                "label": r["label"],
                "db_url": "" if is_def else _decrypt_text(r["db_url"], sanitize=True),
                "is_default": is_def,
                "requires_password": (not is_def) and dialect in {"postgresql", "mysql"},
                "last_connected_at": r["last_connected_at"],
            }
        )
    return items


def get_saved_database(user_id: int, item_id: int) -> dict | None:
    engine = _get_auth_engine()
    with engine.connect() as conn:
        row = conn.execute(
            select(
                saved_databases_table.c.id,
                saved_databases_table.c.dialect,
                saved_databases_table.c.label,
                saved_databases_table.c.db_url,
                saved_databases_table.c.password_hash,
                saved_databases_table.c.is_default,
            ).where(
                and_(
                    saved_databases_table.c.id == item_id,
                    saved_databases_table.c.user_id == user_id,
                )
            )
        ).mappings().first()
    if not row:
        return None
    is_def = bool(row["is_default"])
    return {
        "id": row["id"],
        "dialect": row["dialect"],
        "label": row["label"],
        "db_url": "" if is_def else _decrypt_text(row["db_url"]),
        "password_hash": row["password_hash"] or "",
        "is_default": is_def,
        "requires_password": (not is_def) and row["dialect"] in {"postgresql", "mysql"},
    }


def delete_database_history(user_id: int, item_id: int) -> None:
    engine = _get_auth_engine()
    with engine.begin() as conn:
        conn.execute(
            delete(saved_databases_table).where(
                and_(
                    saved_databases_table.c.id == item_id,
                    saved_databases_table.c.user_id == user_id,
                )
            )
        )
