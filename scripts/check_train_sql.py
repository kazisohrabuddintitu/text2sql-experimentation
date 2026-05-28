"""
Check train/eval splits against the DB and show pass/empty/fail per query.

Usage:
    uv run python scripts/check_train_sql.py --model sonnet-4-6
    uv run python scripts/check_train_sql.py --model gpt-5.4
    uv run python scripts/check_train_sql.py --file input/sonnet-4-6/splits/train.jsonl
"""

import argparse
import json
import re
import sys
from pathlib import Path

import psycopg

DB_URL = "postgresql://text2sql:text2sql@localhost:5433/manufact"


def extract_sql(row: dict) -> tuple[str, str]:
    """Return (question, sql) from ChatML or raw format."""
    if "messages" in row:
        msgs = row["messages"]
        question = next((m["content"] for m in msgs if m["role"] == "user"), "")
        assistant = next((m["content"] for m in msgs if m["role"] == "assistant"), "")
        match = re.search(r"<sql>(.*?)</sql>", assistant, re.DOTALL)
        sql = match.group(1).strip() if match else assistant.strip()
    else:
        question = row.get("utterance", "")
        sql = row.get("sql", "")
    return question[:60], sql


def check_file(path: str, conn) -> dict:
    cur = conn.cursor()
    with open(path) as f:
        rows = [json.loads(l) for l in f if l.strip()]

    label = Path(path).name
    print(f"\n{'='*70}")
    print(f"  {label}  ({len(rows)} examples)")
    print(f"{'='*70}")

    pass_c = empty_c = fail_c = 0
    for i, r in enumerate(rows, 1):
        question, sql = extract_sql(r)
        if not sql:
            fail_c += 1
            print(f"  {i:2}. FAIL   | {question} | no SQL")
            continue
        try:
            cur.execute(sql)
            results = cur.fetchall()
            if results:
                pass_c += 1
                print(f"  {i:2}. PASS ({len(results):3} rows) | {question}")
            else:
                empty_c += 1
                print(f"  {i:2}. EMPTY          | {question}")
        except Exception as e:
            fail_c += 1
            conn.rollback()
            print(f"  {i:2}. FAIL   | {question} | {str(e)[:50]}")

    total = pass_c + empty_c + fail_c
    pct = f"{pass_c/total*100:.0f}%" if total else "n/a"
    print(f"\n  PASS: {pass_c}  EMPTY: {empty_c}  FAIL: {fail_c}  — {pct} pass rate")
    cur.close()
    return {"pass": pass_c, "empty": empty_c, "fail": fail_c, "total": total}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None, help="Model dir name (e.g. sonnet-4-6) — checks both train and eval")
    parser.add_argument("--file", default=None, help="Check a specific file instead")
    args = parser.parse_args()

    if not args.model and not args.file:
        parser.print_help()
        sys.exit(1)

    conn = psycopg.connect(DB_URL)

    if args.file:
        check_file(args.file, conn)
    else:
        base = Path("input") / args.model / "splits"
        train_path = base / "train.jsonl"
        eval_path = base / "eval.jsonl"

        totals = {"pass": 0, "empty": 0, "fail": 0, "total": 0}
        for path in [train_path, eval_path]:
            if not path.exists():
                print(f"\nSkipping {path} (not found)")
                continue
            r = check_file(str(path), conn)
            for k in totals:
                totals[k] += r[k]

        if totals["total"] > 0:
            pct = f"{totals['pass']/totals['total']*100:.0f}%"
            print(f"\n{'='*70}")
            print(f"  COMBINED [{args.model}]  PASS: {totals['pass']}  EMPTY: {totals['empty']}  FAIL: {totals['fail']}  — {pct} pass rate")
            print(f"{'='*70}")

    conn.close()
