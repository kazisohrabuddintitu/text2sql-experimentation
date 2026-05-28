# Database Setup

## v1/

| File | Description |
|------|-------------|
| `manufact_data.sql` | Manufacturing database — 4 tables (newshiftstats, recipestats, reelchange, reelstatistics), 465 rows of tissue paper production data |
| `evaluations_data.sql` | Evaluations database — 4 tables storing eval run history, generated SQL results, and dataset examples from fine-tuning experiments |

## Setup on a new machine

Just run:

```bash
docker compose up -d
```

On a fresh machine (no existing volume), Docker automatically runs both SQL files and creates both databases (`manufact` and `evaluations`) with all data.

## Normalize dates (required every time you start the project)

The manufact database has fixed historical dates. Run this after every `docker compose up -d` so that SQL queries using `CURRENT_DATE` return real data:

```bash
uv run python scripts/normalize_dates.py
```
