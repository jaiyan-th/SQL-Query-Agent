DIALECT = {"postgresql": "postgres", "sqlite": "sqlite", "mysql": "mysql"}
# Restrict database functions to ordinary analytics. Unknown routines may have side effects.
FUNCTIONS = set("""
ABS AGE ARRAY_AGG AVG BOOL_AND BOOL_OR BTRIM CAST CEIL CEILING CHAR_LENGTH
CHARACTER_LENGTH COALESCE CONCAT COUNT CUME_DIST CURRENT_DATE CURRENT_TIME
CURRENT_TIMESTAMP DATE DATE_ADD DATE_DIFF DATE_FORMAT DATE_SUB DATE_TRUNC
DATETIME DENSE_RANK EVERY EXP EXTRACT FIRST_VALUE FLOOR GENERATE_SERIES
GREATEST GROUP_CONCAT IF IIF IFNULL INITCAP INSTR JSON_AGG JSON_ARRAY_LENGTH
JSON_EXTRACT JSONB_AGG JULIANDAY LAG LAST_VALUE LEAD LEAST LEFT LENGTH LN
LOCALTIME LOCALTIMESTAMP LOG LOWER LPAD LTRIM MAX MIN MOD MONTH NOW
NTH_VALUE NTILE NULLIF NUMBER_TO_STR PERCENT_RANK POSITION POWER PRINTF RANK
REPLACE RIGHT ROUND ROW_NUMBER RPAD RTRIM SIGN SPLIT_PART SQRT STDDEV
STDDEV_POP STDDEV_SAMP STRFTIME STRING_AGG STRPOS STR_TO_DATE SUBSTR
SUBSTRING SUM TIME_TO_STR TIMESTAMP_TRUNC TO_CHAR TO_DATE TO_NUMBER
TO_TIMESTAMP TOTAL TRIM TRUNC TRY_CAST TYPEOF UNNEST UPPER VARIANCE VAR_POP
VAR_SAMP YEAR TS_OR_DS_TO_TIMESTAMP TS_OR_DS_TO_DATE AND OR CASE EXISTS
TIME_STR_TO_TIME UNIX_TO_TIME
""".split())


def validate(query, dialect):
    from sqlglot import exp, parse
    from sqlglot.errors import SqlglotError

    if not isinstance(query, str) or not query.strip() or len(query) > 16000:
        raise ValueError("Provide one SELECT statement under 16,000 characters.")
    parser = DIALECT[dialect]
    try:
        statements = parse(query, read=parser)
    except (SqlglotError, RecursionError) as exc:
        raise ValueError("SQL could not be parsed for this database.") from exc
    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
        raise ValueError("Only one read-only SELECT or WITH ... SELECT is allowed.")
    tree = statements[0]
    for node in tree.walk():
        if isinstance(node, (exp.DML, exp.DDL)) or node.key in {
            "into", "lock", "command", "pragma", "attach", "detach", "transaction",
            "set", "propertyeq", "sessionparameter", "parameter", "hint", "use", "copy",
        }:
            raise ValueError("SQL contains a disallowed operation.")
        if isinstance(node, exp.Table) and node.name.lower() in {"users", "saved_databases"}:
            raise ValueError("Access to system authentication tables is disallowed.")
        if isinstance(node, exp.Func):
            fn = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
            if fn.upper() not in FUNCTIONS:
                raise ValueError("Unsupported analytics function: " + fn[:64])
    # Execute the parser's serialization, without vendor-specific comment directives.
    return tree.sql(dialect=parser, comments=False)
