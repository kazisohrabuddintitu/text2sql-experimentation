"""Static SQL checks for the agentic generation loop.

These checks catch common errors BEFORE executing against the DB,
giving the LLM precise feedback to fix them.
"""

import re
from synth.config import VALID_COLUMNS


# Build lookup: column_name -> set of tables that have it
_COLUMN_TO_TABLES: dict[str, set[str]] = {}
for table, cols in VALID_COLUMNS.items():
    for col in cols:
        _COLUMN_TO_TABLES.setdefault(col, set()).add(table)

# All valid table names (lowercase for matching)
_VALID_TABLES = {t.lower() for t in VALID_COLUMNS.keys()}


def check_sql(sql: str) -> str | None:
    """Run static checks on generated SQL.

    Returns None if all checks pass, or an error message string
    that can be sent back to the LLM for correction.
    """
    errors = []

    # 1. Table names must be lowercase and valid
    table_error = _check_tables(sql)
    if table_error:
        errors.append(table_error)

    # 2. Columns must exist in the referenced tables
    col_error = _check_columns(sql)
    if col_error:
        errors.append(col_error)

    # 3. JSONB access must use jsonb_array_elements, not direct column access
    jsonb_error = _check_jsonb_access(sql)
    if jsonb_error:
        errors.append(jsonb_error)

    if errors:
        return "\n".join(errors)
    return None


def _extract_tables_from_sql(sql: str) -> list[str]:
    """Extract table names referenced in FROM and JOIN clauses."""
    # Match FROM/JOIN followed by a table name (possibly quoted)
    pattern = r'(?:FROM|JOIN)\s+"?(\w+)"?'
    matches = re.findall(pattern, sql, re.IGNORECASE)
    return [m for m in matches if m.lower() in _VALID_TABLES or m in VALID_COLUMNS]


def _check_tables(sql: str) -> str | None:
    """Check that table names are valid and lowercase."""
    pattern = r'(?:FROM|JOIN)\s+"(\w+)"'
    quoted_tables = re.findall(pattern, sql, re.IGNORECASE)

    for table in quoted_tables:
        if table.lower() in _VALID_TABLES and table != table.lower():
            return (
                f"Table name \"{table}\" has wrong case. "
                f"Table names must be lowercase without quotes: {table.lower()}"
            )

    # Check for completely invalid tables
    all_refs = re.findall(r'(?:FROM|JOIN)\s+"?(\w+)"?', sql, re.IGNORECASE)
    for ref in all_refs:
        ref_lower = ref.lower()
        if ref_lower not in _VALID_TABLES and ref_lower not in (
            "lateral", "generate_series", "jsonb_array_elements",
        ):
            # Could be a CTE alias — check if defined in WITH
            cte_pattern = rf'\b{re.escape(ref)}\b\s+AS\s*\('
            if not re.search(cte_pattern, sql, re.IGNORECASE):
                return (
                    f"Table or CTE \"{ref}\" does not exist. "
                    f"Valid tables: {', '.join(sorted(_VALID_TABLES))}"
                )

    return None


def _check_columns(sql: str) -> str | None:
    """Check that quoted columns exist in their referenced tables."""
    tables_in_sql = _extract_tables_from_sql(sql)
    if not tables_in_sql:
        return None

    # Build set of valid columns for tables in this query
    valid_cols_for_query = set()
    for table in tables_in_sql:
        table_key = table.lower() if table.lower() in VALID_COLUMNS else table
        if table_key in VALID_COLUMNS:
            valid_cols_for_query.update(VALID_COLUMNS[table_key])

    # Extract quoted column references
    quoted_cols = re.findall(r'"([^"]+)"', sql)

    # Filter out table names, aliases, and SQL keywords
    sql_keywords = {
        "Date", "Recipe", "Machine",  # These are also column names
    }
    known_non_columns = _VALID_TABLES | {"sql", "text", "numeric", "integer", "boolean"}

    errors = []
    for col in quoted_cols:
        # Skip if it's a table name
        if col.lower() in known_non_columns:
            continue
        # Skip JSON field access keys (inside ->> 'field')
        if col in ("Alarm Code", "Alarm Duration (sec)", "Alarm Duration (min)",
                   "Alarm Occurrences", "Alarms Description"):
            continue
        # Check if it's a valid column for any table in this query
        if col not in valid_cols_for_query and col not in _COLUMN_TO_TABLES:
            # Check for common hallucinations
            close_match = _find_close_match(col)
            hint = f" Did you mean \"{close_match}\"?" if close_match else ""
            errors.append(
                f"Column \"{col}\" does not exist in {', '.join(tables_in_sql)}.{hint}"
            )
        elif col in _COLUMN_TO_TABLES and not _COLUMN_TO_TABLES[col].intersection(
            {t.lower() for t in tables_in_sql}
        ):
            valid_tables = ", ".join(sorted(_COLUMN_TO_TABLES[col]))
            errors.append(
                f"Column \"{col}\" exists in {valid_tables} but NOT in "
                f"{', '.join(tables_in_sql)}. Use a different column or JOIN the correct table."
            )

    if errors:
        return "Column errors:\n" + "\n".join(f"  - {e}" for e in errors[:3])
    return None


def _check_jsonb_access(sql: str) -> str | None:
    """Check that Downtime_Info JSONB fields are accessed correctly."""
    sql_upper = sql.upper()

    # Known JSONB field names that models hallucinate as columns
    hallucinated_alarm_cols = [
        "AlarmCode", "Alarm_Code", "AlarmDuration", "AlarmDuration_min",
        "Duration_min", "AlarmDescription", "Alarm_Description",
    ]

    found = []
    for col in hallucinated_alarm_cols:
        # Check if used as a column (quoted)
        if f'"{col}"' in sql:
            found.append(col)
        # Check if used without quotes
        if re.search(rf'\b{col}\b', sql) and f'"{col}"' not in sql:
            found.append(col)

    if found:
        return (
            f"Columns {found} do not exist. Alarm data is inside the JSONB column \"Downtime_Info\".\n"
            f"To access alarm fields, use:\n"
            f"  jsonb_array_elements(\"Downtime_Info\") ->> 'Alarm Code'\n"
            f"  jsonb_array_elements(\"Downtime_Info\") ->> 'Alarm Duration (min)'\n"
            f"  jsonb_array_elements(\"Downtime_Info\") ->> 'Alarms Description'\n"
            f"NOTE: \"Downtime_Info\" is JSONB only on newshiftstats. On recipestats it's TEXT."
        )

    return None


def _find_close_match(col: str) -> str | None:
    """Find the closest matching valid column name."""
    all_cols = set()
    for cols in VALID_COLUMNS.values():
        all_cols.update(cols)

    col_lower = col.lower()
    for valid in all_cols:
        if valid.lower() == col_lower:
            return valid
        # Check if it's a substring match
        if col_lower in valid.lower() or valid.lower() in col_lower:
            return valid

    return None
