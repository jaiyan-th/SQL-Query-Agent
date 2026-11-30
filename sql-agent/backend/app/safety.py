DIALECT = {"postgresql": "postgres", "sqlite": "sqlite", "mysql": "mysql"}
# Restrict database functions to ordinary analytics. Unknown routines may have side effects.
FUNCTIONS = set("""
ABS AGE ANY_VALUE ARRAY_AGG ARRAY_LENGTH ARRAY_TO_STRING ASCII AVG BIT_LENGTH
BOOL_AND BOOL_OR BTRIM CARDINALITY CAST CEIL CEILING CHAR CHAR_LENGTH
CHARACTER_LENGTH CHR COALESCE CONCAT CONCAT_WS COUNT CUME_DIST CURRENT_DATABASE
CURRENT_DATE CURRENT_SCHEMA CURRENT_TIME CURRENT_TIMESTAMP DATE DATE_ADD
DATE_DIFF DATE_FORMAT DATE_PART DATE_SUB DATE_TRUNC DATETIME DENSE_RANK
EVERY EXP EXTRACT FIRST_VALUE FLOOR FORMAT GENERATE_SERIES GREATEST
GROUP_CONCAT IF IFNULL INITCAP INSTR ISNULL JSON_AGG JSON_ARRAY_ELEMENTS
JSON_ARRAY_ELEMENTS_TEXT JSON_ARRAY_LENGTH JSON_BUILD_OBJECT JSON_EXTRACT
JSON_OBJECT_KEYS JSON_TYPEOF JSONB_AGG JSONB_ARRAY_ELEMENTS
JSONB_ARRAY_ELEMENTS_TEXT JSONB_ARRAY_LENGTH JSONB_BUILD_OBJECT JSONB_EACH
JSONB_EACH_TEXT JSONB_EXTRACT_PATH JSONB_EXTRACT_PATH_TEXT JSONB_OBJECT_KEYS
JSONB_TYPEOF JULIANDAY LAG LAST_VALUE LEAD LEAST LEFT LENGTH LN LOCALTIME
LOCALTIMESTAMP LOG LOWER LPAD LTRIM MAX MIN MOD MONTH NOW NTH_VALUE NTILE
NULLIF NUMBER_TO_STR NVL OCTET_LENGTH PERCENT_RANK PG_SIZE_PRETTY PG_TABLE_SIZE
PG_TOTAL_RELATION_SIZE POSITION POWER PRINTF RANK REGEXP_MATCH REGEXP_REPLACE
REPEAT REPLACE REVERSE RIGHT ROUND ROW_NUMBER RPAD RTRIM SIGN SPLIT_PART SQRT
STDDEV STDDEV_POP STDDEV_SAMP STRFTIME STRING_AGG STRING_TO_ARRAY STRPOS
STR_TO_DATE SUBSTR SUBSTRING SUM TIME_TO_STR TIMESTAMP_TRUNC TO_CHAR TO_DATE
TO_NUMBER TO_TIMESTAMP TOTAL TRANSLATE TRIM TRUNC TRY_CAST TYPEOF UNNEST
UPPER VARIANCE VAR_POP VAR_SAMP VERSION YEAR TS_OR_DS_TO_TIMESTAMP
TS_OR_DS_TO_DATE AND OR CASE EXISTS TIME_STR_TO_TIME UNIX_TO_TIME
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
        if isinstance(node, exp.Func):
            fn = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
            if fn.upper() not in FUNCTIONS:
                raise ValueError("Unsupported analytics function: " + fn[:64])
    # Execute the parser's serialization, without vendor-specific comment directives.
    return tree.sql(dialect=parser, comments=False)
