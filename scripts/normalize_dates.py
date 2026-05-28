"""
Normalize DB dates so all tables end at today (CURRENT_DATE).

Run this once after `docker compose up -d` and before `synth generate`.
This ensures SQL training examples using CURRENT_DATE return real data during validation.

Usage:
    uv run python scripts/normalize_dates.py
"""

import psycopg
from datetime import date


DB_URL = "postgresql://text2sql:text2sql@localhost:5433/manufact"


def normalize_dates(db_url: str = DB_URL) -> None:
    today = date.today()
    conn = psycopg.connect(db_url)
    cur = conn.cursor()

    try:
        # Get max date per table group
        cur.execute('SELECT MAX("Date") FROM newshiftstats')
        nss_max = cur.fetchone()[0]

        cur.execute('SELECT MAX("Date") FROM reelchange')
        rc_max = cur.fetchone()[0]

        cur.execute('SELECT MAX("Date") FROM reelstatistics')
        rst_max = cur.fetchone()[0]

        if not nss_max:
            print("ERROR: newshiftstats is empty. Run docker compose up -d first.")
            return

        nss_offset = (today - nss_max).days
        rc_offset = (today - rc_max).days
        rst_offset = (today - rst_max).days

        print(f"Today: {today}")
        print(f"newshiftstats/recipestats max: {nss_max} → shifting +{nss_offset} days")
        print(f"reelchange max:                {rc_max} → shifting +{rc_offset} days")
        print(f"reelstatistics max:            {rst_max} → shifting +{rst_offset} days")
        print()

        # newshiftstats and recipestats share the same customers → same offset
        for table in ("newshiftstats", "recipestats"):
            cur.execute(f"""
                UPDATE {table} SET
                    "Date"      = "Date"      + INTERVAL '{nss_offset} days',
                    shift_start = shift_start + INTERVAL '{nss_offset} days',
                    shift_end   = shift_end   + INTERVAL '{nss_offset} days'
            """)
            print(f"  {table}: {cur.rowcount} rows shifted")

        # reelchange
        cur.execute(f"""
            UPDATE reelchange SET
                "Date"            = "Date"            + INTERVAL '{rc_offset} days',
                shift_start       = shift_start       + INTERVAL '{rc_offset} days',
                shift_end         = shift_end         + INTERVAL '{rc_offset} days',
                start_reel_change = start_reel_change + INTERVAL '{rc_offset} days'
        """)
        print(f"  reelchange: {cur.rowcount} rows shifted")

        # reelstatistics
        cur.execute(f"""
            UPDATE reelstatistics SET
                "Date"           = "Date"           + INTERVAL '{rst_offset} days',
                shift_start      = shift_start      + INTERVAL '{rst_offset} days',
                shift_end        = shift_end        + INTERVAL '{rst_offset} days',
                "Unwinding_start"= "Unwinding_start"+ INTERVAL '{rst_offset} days'
        """)
        print(f"  reelstatistics: {cur.rowcount} rows shifted")

        conn.commit()
        print()
        print("Done! All tables now end at today's date.")
        print("You can now run: uv run synth generate ...")

    except Exception as e:
        conn.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    normalize_dates()
