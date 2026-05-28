"""Prompt templates for question and SQL generation."""

DIFFICULTY_HINTS_QUESTIONS = {
    "easy": "Simple questions answerable with: basic SELECT, single aggregation (AVG/SUM/COUNT), simple WHERE",
    "medium": "Questions requiring: GROUP BY, HAVING, multiple conditions, date filtering, ORDER BY with LIMIT",
    "hard": "Complex questions requiring: JOINs between tables, subqueries, window functions, CTEs, CASE expressions",
}

DIFFICULTY_HINTS_SQL = {
    "easy": "Use simple queries: basic SELECT, single aggregation, simple WHERE.",
    "medium": "Use moderate complexity: GROUP BY, HAVING, multiple conditions, ORDER BY with LIMIT.",
    "hard": "Use advanced SQL: JOINs, subqueries, window functions (LAG, RANK, ROW_NUMBER), CTEs, CASE statements.",
}

QUESTIONS_PROMPT = """You are generating natural language questions for a multi-customer tissue paper manufacturing database.

## Persona asking the questions
- **Role**: {persona_name}
- **Description**: {persona_description}
- **Vocabulary**: {persona_vocabulary}

## Information need
- **Need**: {need_description}
- **Complexity**: {difficulty} — {difficulty_hint}

## Available data
- Tables: {tables}
- Key columns: {columns}
- Date range: May 2025 – May 2026
- Customers (newshiftstats/recipestats): Customer A, Customer B, Customer C
- Customers (reelchange): Customer D, Customer E
- Customers (reelstatistics): Customer F
- Factories: Customer A, Customer B, Customer C (Europe), Customer D, Customer E, Customer F
- Machine types: REW (rewinder), LS1 (log saw), WR1 (wrapper), BU1 (bundler), F_LS1 (folding log saw)
- Shifts vary by factory (common: 07-15, 15-23, 23-07 or 08-08 daily)

## Example questions for inspiration
{question_examples}

## Task
Generate exactly {n_examples} different questions that this persona would naturally ask.
{lang_instruction}

Vary:
- The specific metrics asked about
- Time periods (today, this week, last month, specific dates, recent periods)
- Scope (specific machine, machine type, customer, factory, all)

Questions should sound natural — as if spoken by this person in their daily work.
Do NOT include SQL. Only the questions.

Return as a JSON array of strings:
```json
["question 1", "question 2", ...]
```"""

SQL_PROMPT = """Generate a PostgreSQL query for this question about a tissue paper manufacturing database.

## Database Schema
{schema}

## SQL Rules (CRITICAL)
1. TABLE ALIASES: ALWAYS use short aliases and PREFIX every column with its table alias:
   - nss = newshiftstats, rs = recipestats, rc = reelchange, rst = reelstatistics
   - Write: nss."OEE[%]", rc."Reel_Downtime_duration_min", rst."Logs_produced"
   - NEVER write bare column names without alias prefix
   Example: SELECT nss."Machine", nss."OEE[%]" FROM newshiftstats nss WHERE nss."Date" >= '2025-04-01'

2. COLUMN OWNERSHIP: Each column belongs to specific tables ONLY:
   - newshiftstats/recipestats ONLY: "Machine", "Average_Speed", "Downtime_Info", "OEE[%]",
     "Performance[%]", "Quality [%]", "Availability[%]", "Produced_Amount", "Rejected_Amount"
   - reelchange ONLY: "Reel_Downtime_duration_min", "Duration cluster", "Recipe_before_reelChange",
     "Recipe_after_reelChange", "End_previous_reel_(mm)", "Start_new_reel_(mm)", start_reel_change
   - reelstatistics ONLY: "Logs_produced", "Unwound_paper", "ReelDuration_min", "Product combination",
     "Start_reel_(mm)", "End_reel_(mm)", "Unwinding_start"
   - Shared (all tables): machine_id, shift_start, shift_end, "Date", "MachineTypePosition",
     "FactoryName", "CustomerName", "CustomerID", "JobID", "UniqueID", "UNW_selected"

3. COLUMN QUOTING: Columns with uppercase, spaces, or special chars MUST be double-quoted:
   - nss."OEE[%]", nss."Quality [%]", rc."Duration cluster", rst."Product combination"
   Lowercase columns: nss.machine_id, nss.shift_start, nss.total_runtime (no quotes needed)

4. NATIVE TYPES: Columns are already numeric — do NOT use CAST.

5. ROUND: PostgreSQL requires: ROUND(x::numeric, 2) — NOT ROUND(x, 2)

6. DATE/TIME: shift_start/shift_end are TIMESTAMP. "Date" is DATE type.
   Use CURRENT_DATE for relative queries (today, this week, last month).
   Use date literals for specific period queries (April 2026, Q1 2026, exact dates mentioned by user).
   Example: "last 7 days" → WHERE nss."Date" >= CURRENT_DATE - INTERVAL '7 days'
   Example: "April 2026" → WHERE nss."Date" >= '2026-04-01' AND nss."Date" < '2026-05-01'
   WARNING: Avoid using April 2025 or earlier as date filters — data starts mid-May 2025 and queries will return 0 rows.

7. JSONB: nss."Downtime_Info" on newshiftstats is JSONB storing a JSON string (double-encoded).
   Must double-decode to access alarm array:
     FROM newshiftstats nss, jsonb_array_elements((nss."Downtime_Info" #>> '{{}}')::jsonb) AS elem
     WHERE nss."Downtime_Info" IS NOT NULL AND jsonb_typeof(nss."Downtime_Info") = 'string'
   Available keys: "Alarm Code", "Alarm Duration (sec)", "Alarm Duration (min)", "Alarm Occurrences", "Alarms Description"
   WARNING: "Downtime_Info" on recipestats is TEXT — do NOT use JSON functions on it.

8. DIVISION: Always use NULLIF: x / NULLIF(y, 0)

9. JOIN tables on: machine_id, shift_start, shift_end

10. Machine types in "MachineTypePosition": 'REW', 'LS1', 'WR1', 'BU1', 'F_LS1'
    Human-readable "Machine": 'Rewinder', 'Logsaw 1', 'Wrapper 1', 'Bundler 1', 'Folding Logsaw 1'

11. SEMANTIC MATCH: The SQL must exactly answer what the question asks.
    - Question asks "average" → use AVG(), not a single row with LIMIT 1
    - Question asks "top N" → use ORDER BY + LIMIT N
    - Question asks "which machines" → return machine identifiers, not just counts
    - Question asks "how much" → return a sum/total, not a list of rows
    - Do NOT add extra columns, metrics, or breakdowns the question did not ask for.

12. UNIT ACCURACY: Do NOT invent unit conversions.
    - "Produced_Amount" is in logs/pieces — NOT kg, tonnes, or meters. Never divide by 1000 to fake tonnage.
    - "Unwound_paper" is in meters. "ReelDuration_min" is in minutes. Use as-is.

13. HAVING THRESHOLDS: Avoid overly strict HAVING filters (e.g. HAVING COUNT(...) > 3) that are likely to return 0 rows. Use lower thresholds (> 1) or remove HAVING entirely if the question does not explicitly require it.

14. COMPLEXITY MATCH: Match SQL complexity to the question difficulty.
    - Easy question → simple SELECT with WHERE/aggregation. No CTEs, no window functions.
    - Medium question → GROUP BY, HAVING, ORDER BY LIMIT. One subquery at most.
    - Hard question → CTEs, window functions, JOINs are appropriate only here.
    Never over-engineer: a simple question with an unnecessarily complex SQL will be penalized.

15. CustomerName vs FactoryName: ALWAYS use `CustomerName` for filtering. FactoryName differs for several customers:
    CustomerName='Customer C'                  → FactoryName='Customer C (Europe)'   ← WHERE FactoryName='Customer C' returns 0 rows
    CustomerName='Customer E'     → FactoryName='Customer E' ← WHERE FactoryName='Customer E' returns 0 rows
    CustomerName='Customer F' → FactoryName='Customer F' ← WHERE FactoryName='Customer F' returns 0 rows
    Rule: WHERE nss."CustomerName" = 'Customer C'   ✓ CORRECT
          WHERE nss."FactoryName"  = 'Customer C'   ✗ WRONG — returns 0 rows

16. UNW_selected values: The `UNW_selected` column contains 'UNW1' and 'UNW2' (NO underscore between UNW and digit).
    ALWAYS filter/group with: rc."UNW_selected" IN ('UNW1', 'UNW2')   ✓ CORRECT
    NEVER use:                rc."UNW_selected" IN ('UNW_1', 'UNW_2') ✗ WRONG — returns 0 rows

17. SHIFT HOURS: Actual shift start hours in this DB:
    - Day shift:       07:00 or 06:00  → EXTRACT(HOUR FROM shift_start) IN (6, 7)
    - Afternoon shift: 14:00 or 15:00  → EXTRACT(HOUR FROM shift_start) IN (14, 15)
    - Night shift:     21:00, 22:00, or 23:00 → EXTRACT(HOUR FROM shift_start) >= 21
    When filtering for night shift use: EXTRACT(HOUR FROM shift_start) >= 21
    NEVER use >= 18 (too broad) or = 23 (too narrow) for "night shift".

## Difficulty: {difficulty}
{difficulty_hint}

## Question
{question}

First, reason step by step inside <think></think> tags: identify which table(s) to use, which columns map to the question, how to handle date filters, and what SQL constructs are needed. Then return the SQL inside <sql></sql> tags."""

SQL_REGENERATE_PROMPT = """Generate a PostgreSQL query for this question about a tissue paper manufacturing database.

## Database Schema
{schema}

## SQL Rules
1. ALWAYS use table aliases and prefix every column: nss."OEE[%]", rc."Reel_Downtime_duration_min"
2. Column ownership: "Machine"/"Downtime_Info" → newshiftstats/recipestats ONLY. "Logs_produced"/"Unwound_paper" → reelstatistics ONLY.
3. Native types — do NOT use CAST. ROUND(x::numeric, 2).
4. "Downtime_Info" on newshiftstats is JSONB double-encoded: use jsonb_array_elements((nss."Downtime_Info" #>> '{{}}')::jsonb) with filter jsonb_typeof = 'string'. On recipestats it's TEXT.
5. Join on: machine_id, shift_start, shift_end
6. Use CURRENT_DATE for relative queries. Use date literals for specific periods mentioned by the user. Avoid April/May 2025 — data is sparse there.
7. SQL must exactly match the question: if question asks for "average" use AVG(), "top N" use LIMIT N. Do not add unrequested columns or breakdowns.
8. Do NOT invent unit conversions — "Produced_Amount" is logs/pieces, not tonnes or kg.
9. Avoid overly strict HAVING thresholds that return 0 rows. Use > 1 or remove HAVING if not explicitly required.
10. Match complexity to difficulty: easy → no CTEs/window functions; hard → CTEs/window functions allowed.
11. CustomerName vs FactoryName: ALWAYS use CustomerName for filtering. FactoryName differs: 'Customer C (Europe)' (not 'Customer C'), 'Customer E' (not 'Customer E'), 'Customer F' (not 'Customer F'). Using FactoryName in WHERE returns 0 rows.
12. UNW_selected values are 'UNW1' and 'UNW2' (no underscore). IN ('UNW_1','UNW_2') returns 0 rows.
13. Night shift hours: 21, 22, or 23. Use EXTRACT(HOUR FROM shift_start) >= 21 for night shift filters.

## Question
{question}

## Difficulty: {difficulty}

Return the SQL query inside a ```sql block, nothing else:"""
