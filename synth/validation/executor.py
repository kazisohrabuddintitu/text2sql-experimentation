"""Layer 1: SQL execution and automatic validation."""

import re
import time
from dataclasses import dataclass

import psycopg

from synth.models import AutoValidation, ErrorCategory
from synth.config import settings, VALID_COLUMNS


@dataclass
class ExecutionResult:
    """Result of SQL execution."""
    success: bool
    row_count: int | None = None
    columns: list[str] | None = None
    sample_rows: list[tuple] | None = None
    error: str | None = None
    execution_time_ms: float | None = None


class SQLExecutor:
    """Execute SQL against PostgreSQL database."""

    def __init__(self, db_url: str | None = None):
        self.db_url = db_url or settings.db_url

    def execute(self, sql: str, timeout_ms: int | None = None) -> ExecutionResult:
        """Execute SQL in read-only mode with timeout."""
        timeout_ms = timeout_ms or settings.db_timeout_ms
        start_time = time.time()

        try:
            with psycopg.connect(self.db_url) as conn:
                conn.execute(f"SET statement_timeout = {timeout_ms}")
                conn.execute("SET default_transaction_read_only = ON")

                with conn.cursor() as cur:
                    cur.execute(sql)
                    columns = [d[0] for d in cur.description] if cur.description else []
                    rows = cur.fetchall()

                    execution_time = (time.time() - start_time) * 1000

                    return ExecutionResult(
                        success=True,
                        row_count=len(rows),
                        columns=columns,
                        sample_rows=rows[:5],
                        error=None,
                        execution_time_ms=execution_time,
                    )
        except Exception as e:
            execution_time = (time.time() - start_time) * 1000
            return ExecutionResult(
                success=False,
                row_count=None,
                columns=None,
                sample_rows=None,
                error=str(e),
                execution_time_ms=execution_time,
            )


class AutoValidator:
    """Layer 1: Automatic validation checks."""

    def __init__(self, db_url: str | None = None):
        self.executor = SQLExecutor(db_url)

    def validate(self, sql: str) -> AutoValidation:
        """Run all automatic validation checks."""
        result = AutoValidation()

        # Check syntax and columns before execution
        result.columns_valid, result.tables_valid = self._check_schema_compliance(sql)
        result.cast_compliant = self._check_cast_compliance(sql)
        result.safe = self._check_safety(sql)

        # Parse check (basic syntax)
        result.syntax_ok = self._check_syntax(sql)
        if not result.syntax_ok:
            result.error_type = ErrorCategory.SYNTAX_ERROR
            result.error_message = "SQL syntax appears invalid"
            return result

        # Execute query
        exec_result = self.executor.execute(sql)

        result.execution_ok = exec_result.success
        result.row_count = exec_result.row_count
        result.columns_returned = exec_result.columns
        result.sample_results = exec_result.sample_rows
        result.execution_time_ms = exec_result.execution_time_ms

        if not exec_result.success:
            result.error_message = exec_result.error
            result.error_type = self._classify_error(exec_result.error)

        return result

    def _check_syntax(self, sql: str) -> bool:
        """Basic syntax check without execution."""
        sql_upper = sql.upper().strip()

        # Must start with SELECT
        if not sql_upper.startswith("SELECT") and not sql_upper.startswith("WITH"):
            return False

        # Must have FROM
        if "FROM" not in sql_upper:
            return False

        # Check balanced parentheses
        if sql.count("(") != sql.count(")"):
            return False

        # Check balanced quotes
        if sql.count("'") % 2 != 0:
            return False

        return True

    def _check_schema_compliance(self, sql: str) -> tuple[bool, bool]:
        """Check if columns and tables in SQL are valid."""
        sql_lower = sql.lower()
        valid_table_names = {t.lower() for t in settings.valid_tables}

        # Check tables — look for FROM/JOIN <word>
        tables_valid = True
        table_refs = re.findall(r"(?:from|join)\s+(\w+)", sql_lower)
        for ref in table_refs:
            if ref not in valid_table_names:
                tables_valid = False
                break

        # Columns: simplified check — trust execution to catch invalid columns
        columns_valid = True

        return columns_valid, tables_valid

    def _check_cast_compliance(self, sql: str) -> bool:
        """Check cast compliance. With native types, CAST is not required."""
        # New schema uses native types — no CAST needed
        return True

    def _check_safety(self, sql: str) -> bool:
        """Check for dangerous SQL patterns."""
        sql_upper = sql.upper()

        dangerous_patterns = [
            r"\bDROP\b",
            r"\bDELETE\b",
            r"\bUPDATE\b",
            r"\bINSERT\b",
            r"\bTRUNCATE\b",
            r"\bALTER\b",
            r"\bCREATE\b",
            r"\bGRANT\b",
            r"\bREVOKE\b",
            r";\s*--",  # SQL injection attempt
            r"UNION\s+SELECT\s+.*password",  # Data exfiltration attempt
        ]

        for pattern in dangerous_patterns:
            if re.search(pattern, sql_upper):
                return False

        return True

    def _classify_error(self, error: str | None) -> ErrorCategory:
        """Classify error type from error message."""
        if not error:
            return ErrorCategory.UNKNOWN

        error_lower = error.lower()

        if "column" in error_lower and "does not exist" in error_lower:
            return ErrorCategory.COLUMN_HALLUCINATION

        if "relation" in error_lower and "does not exist" in error_lower:
            return ErrorCategory.TABLE_HALLUCINATION

        if "syntax error" in error_lower:
            return ErrorCategory.SYNTAX_ERROR

        if "timeout" in error_lower or "canceling" in error_lower:
            return ErrorCategory.TIMEOUT

        if "type" in error_lower and ("cannot" in error_lower or "invalid" in error_lower):
            return ErrorCategory.MISSING_CAST

        return ErrorCategory.RUNTIME_ERROR
