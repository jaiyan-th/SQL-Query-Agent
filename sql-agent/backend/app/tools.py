import math
from datetime import date, time
from decimal import Decimal

from sqlalchemy import inspect
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from . import db
from .config import ROW_CAP
from .safety import validate


def tool(name, description, fields):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": fields, "required": list(fields),
                           "additionalProperties": False}}}


TOOLS = [
    tool("list_tables", "List available database tables.", {}),
    tool("describe_table", "Inspect columns, keys and up to three sample rows.", {"table_name": {"type": "string"}}),
    tool("run_sql", "Run one read-only SELECT. Returns up to 100 rows, or an error.", {"query": {"type": "string"}}),
]


SYSTEM_SCHEMAS = {"information_schema", "pg_catalog", "pg_toast"}


def _is_system_schema(schema_name, default_schema):
    if not schema_name or schema_name == default_schema:
        return False
    low = schema_name.lower()
    return low in SYSTEM_SCHEMAS or low.startswith("pg_temp_") or low.startswith("pg_toast_temp_")


def _parse_table_ref(target):
    if "." in target:
        sch, tbl = target.split(".", 1)
        return sch, tbl
    return None, target


def _quote_table_ref(conn, target):
    prep = conn.dialect.identifier_preparer
    sch, tbl = _parse_table_ref(target)
    if sch:
        return f"{prep.quote_identifier(sch)}.{prep.quote_identifier(tbl)}"
    return prep.quote_identifier(tbl)


def _allowed_tables(inspector, dialect_name=None):
    default_schema = getattr(inspector, "default_schema_name", None)
    names = []
    seen = set()

    def add_items(items, schema_name=None):
        for item in items:
            full = f"{schema_name}.{item}" if schema_name and schema_name != default_schema else item
            if full not in seen:
                seen.add(full)
                names.append(full)

    try:
        add_items(inspector.get_table_names())
    except Exception:
        pass
    try:
        add_items(inspector.get_view_names())
    except Exception:
        pass

    if dialect_name == "postgresql":
        try:
            schemas = inspector.get_schema_names()
        except Exception:
            schemas = []
        for sch in schemas:
            if sch == default_schema or _is_system_schema(sch, default_schema):
                continue
            try:
                add_items(inspector.get_table_names(schema=sch), sch)
            except Exception:
                pass
            try:
                add_items(inspector.get_view_names(schema=sch), sch)
            except Exception:
                pass

    return sorted(names)


def _resolve_target(target, allowed):
    cleaned = target.strip().strip('"').strip("`").strip("[]")
    if cleaned in allowed:
        return cleaned
    low = cleaned.lower()
    for name in allowed:
        if name.lower() == low:
            return name
    return None


def schema(include_counts: bool = True):
    with db.read_connection() as conn:
        inspector = inspect(conn)
        result = []
        for name in _allowed_tables(inspector, conn.dialect.name):
            sch, tbl = _parse_table_ref(name)
            cols = []
            try:
                raw_cols = inspector.get_columns(tbl, schema=sch) if sch else inspector.get_columns(tbl)
                cols = [
                    {"name": c["name"], "type": str(c["type"]), "nullable": bool(c.get("nullable", True))}
                    for c in raw_cols
                ]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                try:
                    quoted = _quote_table_ref(conn, name)
                    with conn.exec_driver_sql(f"SELECT * FROM {quoted} LIMIT 0") as res:
                        cols = [{"name": k, "type": "unknown", "nullable": True} for k in res.keys()]
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    cols = []

            pk = []
            try:
                pk_info = inspector.get_pk_constraint(tbl, schema=sch) if sch else inspector.get_pk_constraint(tbl)
                pk = pk_info.get("constrained_columns", []) or []
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass

            fks = []
            try:
                raw_fks = inspector.get_foreign_keys(tbl, schema=sch) if sch else inspector.get_foreign_keys(tbl)
                fks = [
                    {
                        "columns": k["constrained_columns"],
                        "table": k["referred_table"],
                        "target_columns": k["referred_columns"],
                    }
                    for k in raw_fks
                ]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass

            row_count = None
            if include_counts:
                try:
                    quoted = _quote_table_ref(conn, name)
                    row_count = conn.exec_driver_sql(f"SELECT COUNT(*) FROM {quoted}").scalar_one()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    row_count = None

            result.append({
                "name": name,
                "columns": cols,
                "primary_key": pk,
                "foreign_keys": fks,
                "row_count": row_count,
            })
        return result


def json_value(v):
    if v is None or isinstance(v, (str, int, bool)):
        return v
    if isinstance(v, (float, Decimal)):
        n = float(v)
        return n if math.isfinite(n) else None
    if isinstance(v, (date, time)):
        return v.isoformat()
    if isinstance(v, (bytes, bytearray, memoryview)):
        return "[binary]"
    return str(v)


def rows(result, cap):
    chunk = result.fetchmany(cap + 1)
    return {"columns": list(result.keys()), "rows": [[json_value(v) for v in r] for r in chunk[:cap]],
            "truncated": len(chunk) > cap}


def dispatch(name, args):
    with db.read_connection() as conn:
        inspector = inspect(conn)
        allowed = _allowed_tables(inspector, conn.dialect.name)
        if name == "list_tables" and not args:
            return {"tables": allowed}
        if name == "describe_table" and set(args) == {"table_name"}:
            target = _resolve_target(str(args["table_name"]), allowed)
            if not target:
                raise ValueError("Unknown table. Check list_tables.")
            sch, tbl = _parse_table_ref(target)
            quoted = _quote_table_ref(conn, target)
            columns = []
            try:
                raw_cols = inspector.get_columns(tbl, schema=sch) if sch else inspector.get_columns(tbl)
                columns = [{"name": c["name"], "type": str(c["type"])} for c in raw_cols]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            try:
                pk = (inspector.get_pk_constraint(tbl, schema=sch) if sch else inspector.get_pk_constraint(tbl)).get("constrained_columns", []) or []
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                pk = []
            try:
                raw_fks = inspector.get_foreign_keys(tbl, schema=sch) if sch else inspector.get_foreign_keys(tbl)
                fks = [{"columns": k["constrained_columns"], "table": k["referred_table"],
                        "target_columns": k["referred_columns"]} for k in raw_fks]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                fks = []
            sample = {"columns": [], "rows": [], "truncated": False}
            try:
                with conn.exec_driver_sql(f"SELECT * FROM {quoted} LIMIT 3") as res:
                    sample = rows(res, 3)
                    if not columns and sample["columns"]:
                        columns = [{"name": k, "type": "unknown"} for k in sample["columns"]]
            except (DBAPIError, SQLAlchemyError, Exception):
                try:
                    conn.rollback()
                except Exception:
                    pass
                sample = {"columns": [], "rows": [], "truncated": False, "note": "Sample rows unavailable for this table."}
            return {"name": target, "columns": columns, "primary_key": pk, "foreign_keys": fks, "sample": sample}
        if name == "run_sql" and set(args) == {"query"}:
            sql = validate(args["query"], conn.dialect.name)
            # Bind no parameters. Avoid interpolation of literal percent signs by DBAPI drivers.
            conn = conn.execution_options(stream_results=True, no_parameters=True)
            try:
                with conn.exec_driver_sql(sql) as result:
                    return {**rows(result, ROW_CAP), "sql": sql}
            except DBAPIError as exc:
                # Only expose query diagnostics; never connection strings, hostnames or driver reprs.
                if exc.connection_invalidated:
                    raise ValueError("Database connection was interrupted.") from exc
                msg = str(exc.orig).lower()
                for marker, advice in [
                    ("column", "Column error. Check column names, types and grouping."),
                    ("table", "Table error. Check table names and aliases."),
                    ("function", "Function unavailable. Check the SQL dialect."),
                    ("syntax", "Syntax error. Rewrite for this SQL dialect."),
                    ("ambiguous", "Ambiguous reference. Qualify the column with its table."),
                    ("interrupt", "Query timed out. Simplify the query."),
                    ("timeout", "Query timed out. Simplify the query."),
                ]:
                    if marker in msg:
                        raise ValueError(advice) from exc
                raise ValueError("Database rejected the query. Inspect the schema and revise.") from exc
        raise ValueError("Unknown tool or invalid arguments.")
