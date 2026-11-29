import sqlglot
from sqlglot import exp

ALLOWED_ROOT_TYPES = (exp.Select, exp.Union)

_FORBIDDEN_NAMES = [
    "Drop", "Delete", "Update", "Insert", "Alter",
    "Create", "Command", "Merge", "TruncateTable",
    "Grant", "Revoke", "Set", "Pragma", "Copy", "LoadData"
]
FORBIDDEN_NODES = tuple(
    getattr(exp, name) for name in _FORBIDDEN_NAMES if hasattr(exp, name)
)


def validate_sql_ast(sql: str) -> tuple[bool, str, bool]:
    """
    Validates that the SQL is a single read-only SELECT statement.
    Returns: (is_valid, message, is_security_block)
    """
    if not sql or not sql.strip():
        return False, "Empty SQL query.", False

    try:
        parsed_statements = sqlglot.parse(sql, read="duckdb")
    except Exception as e:
        return False, f"SQL syntax error: {str(e)}", False

    if len(parsed_statements) != 1 or parsed_statements[0] is None:
        return False, "Only a single SQL statement is allowed.", True

    ast = parsed_statements[0]

    # Ensure root statement is strictly a SELECT or UNION (CTEs live inside Select.args['with'])
    if not isinstance(ast, ALLOWED_ROOT_TYPES):
        return (
            False,
            f"Security Guardrail Blocked: Statement type '{type(ast).__name__}' is forbidden. Only read-only SELECT queries are permitted.",
            True,
        )

    # Walk the entire AST to ensure no nested DML/DDL or file-read functions exist
    for node in ast.walk():
        if isinstance(node, FORBIDDEN_NODES):
            return (
                False,
                f"Security Guardrail Blocked: Forbidden SQL operation '{type(node).__name__}' detected.",
                True,
            )
        if isinstance(node, exp.Anonymous) and node.name.lower() in {
            "read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto", "glob"
        }:
            return (
                False,
                f"Security Guardrail Blocked: External file function '{node.name}' is forbidden.",
                True,
            )

    return True, "Valid read-only query.", False