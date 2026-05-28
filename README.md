# Text-to-SQL Experimentation

Fine-tuning small LLMs to generate PostgreSQL queries from natural language questions about tissue paper manufacturing data (multi-customer, multi-machine).

**Best model**: Qwen3-4B GRPO v3 — **92.9% pass rate** on 141-sample eval (real PostgreSQL).

---

## Repository Structure

```
text2sql-experimentation/
├── database/                        # Database dumps — auto-loaded by Docker on fresh volume
│   ├── README.md
│   └── v1/
│       ├── manufact_data.sql    # Manufacturing DB (4 tables, 465 rows)
│       └── evaluations_data.sql # Evaluations DB (run history + results)
│
├── input/                       # Generated training datasets (one folder per generator model)
│   ├── README.md
│   ├── haiku-4-5/splits/        # ACTIVE: 859 train + 141 eval (ChatML + <think> + <sql>)
│   ├── sonnet-4-6/
│   ├── gpt-5.4/
│   └── gpt-5.4-mini/
│
├── notebooks/                   # Colab training/inference notebooks
│   ├── baseline/
│   │   ├── with_thinking/       # Inference with <think> blocks
│   │   └── without_thinking/    # Inference without <think> blocks (SQL-only)
│   ├── sft/
│   │   ├── with_thinking/       # SFT training + inference (think enabled)
│   │   └── without_thinking/    # SFT training + inference (SQL-only)
│   └── grpo/
│       └── with_thinking/       # GRPO training + inference
│
├── evaluations/                 # Inference result xlsx files + eval outputs
│   └── README.md
│
├── schema/                      # DB schema documentation + annotated schema for prompts
│   ├── schema_combined.txt      # Used by synth for SQL generation prompts
│   └── data_profile.json        # Used by synth for coverage tracking
│
├── synth/                       # Synthetic data generation library (CLI: uv run synth)
│   ├── cli.py                   # Main CLI + system prompt (17 SQL rules)
│   ├── config.py                # Settings, valid columns, date range
│   ├── generation/prompts.py    # SQL + question generation prompts
│   ├── personas/                # 6 user personas (yaml)
│   └── validation/              # Auto + LLM scoring
│
├── api/                         # FastAPI backend (leaderboard + eval runs)
├── frontend/                    # Vue.js leaderboard UI
├── scripts/
│   ├── normalize_dates.py       # Shift DB dates to end at today — run after every docker up
│   ├── check_train_sql.py       # Validate train/eval SQL against live DB
│   └── report_plots.py          # Generate benchmark figures (docs/figures/)
├── docs/
│   ├── REPORT.md                # Full internal experiment report (English)
│   ├── REPORT_SUMMARY.md        # 2-page stakeholder summary (Italian)
│   └── figures/                 # Auto-generated benchmark plots
├── docker-compose.yaml
└── BENCHMARK_RESULTS.md         # All model eval results
```

---

## How to Use This Project

There are three ways to use this project depending on what you want to do.

---

### Before anything — First-time setup (do this once)

**Requirements**: Docker, Python 3.11+, [uv](https://docs.astral.sh/uv/)

```bash
# 1. Clone the repo
git clone <repo-url>
cd text2sql-experimentation

# 2. Install Python dependencies
uv sync

# 3. Start all services (PostgreSQL + API + Frontend)
docker compose up -d
```

Services available after startup:
- PostgreSQL: `postgresql://text2sql:text2sql@localhost:5433/manufact`
- API: `http://localhost:8000`
- Frontend (leaderboard): `http://localhost:8080`

On a fresh machine with no existing Docker volume, both databases (`manufact` and `evaluations`) are restored automatically from `database/v1/`.

---

### Every time you start the project — normalize dates + verify queries

**Always run these two commands after `docker compose up -d`:**

```bash
# Shift DB dates to today so SQL queries return real data
uv run python scripts/normalize_dates.py

# Verify all train + eval SQL queries still pass against the DB (checks both in one run)
uv run python scripts/check_train_sql.py --model haiku-4-5
```

> **Why normalize?** The DB has historical data with fixed dates. Training SQL uses `CURRENT_DATE` for relative filters ("today", "last 7 days"). Without normalizing, these queries return empty results and training data validation breaks.

> **Why check queries?** Confirms all 859 train + 141 eval examples still return valid results from the DB before any training run.

---

### Option A — Full pipeline: train a new model from scratch

**1. Generate synthetic queries** (or skip and use existing dataset in `input/haiku-4-5/splits/`):

```bash
uv run synth generate --n-easy 155 --n-medium 205 --n-hard 140
```

**2. Normalize dates and verify queries** (see above).

**3. SFT training on Google Colab:**

> Runtime → Change runtime type → **A100 GPU** + **High RAM**

- Open `notebooks/sft/with_thinking/sft_training_text2sql_with_thinking.ipynb`
- Upload `input/haiku-4-5/splits/train.jsonl` and `eval.jsonl` when prompted
- Set `HF_REPO` to your HuggingFace repo name
- Run all cells — adapter is pushed to HuggingFace Hub at the end

**4. GRPO training on Google Colab:**

- Open `notebooks/grpo/with_thinking/grpo_training_text2sql_with_thinking.ipynb`
- Upload `database/v1/manufact_data.sql` when prompted (restores DB inside Colab)
- Upload `input/haiku-4-5/splits/train.jsonl` and `eval.jsonl` when prompted
- Set `SFT_ADAPTER_REPO` to the adapter from step 3
- Set `HF_REPO` to your new GRPO adapter name
- Run all cells — GRPO adapter is pushed to HuggingFace Hub at the end

**5. Inference on Google Colab:**

- Open `notebooks/grpo/with_thinking/grpo_inference_text2sql_with_thinking.ipynb`
- Set `SFT_ADAPTER_REPO` and `GRPO_ADAPTER_REPO` to the repos from steps 3 and 4
- Upload `input/haiku-4-5/splits/eval.jsonl` when prompted
- Run all cells — a `.xlsx` file is downloaded at the end

**6. Evaluate locally:**

- Move the downloaded `.xlsx` into the `evaluations/` folder
- Run:

```bash
uv run synth evaluate --input evaluations/<file>.xlsx
```

---

### Option B — Run inference only (using an existing trained model)

Use this if you want to test an already trained model without retraining.

**1. Open Google Colab (A100 GPU + High RAM):**

- Open `notebooks/grpo/with_thinking/grpo_inference_text2sql_with_thinking.ipynb`
- Set:
  ```python
  SFT_ADAPTER_REPO  = "kazisohrab/qwen3-4b-text2sql-sft-v4"
  GRPO_ADAPTER_REPO = "kazisohrab/qwen3-4b-text2sql-grpo-v3"  # current best
  ```
- Upload `input/haiku-4-5/splits/eval.jsonl` when prompted
- Run all cells — a `.xlsx` file is downloaded at the end

**2. Evaluate locally:**

```bash
docker compose up -d
uv run python scripts/normalize_dates.py
uv run synth evaluate --input evaluations/<file>.xlsx
```

---

### Option C — View results in the leaderboard UI

Use this if you want to visually explore results in the browser without running any scripts.

**1. Start the project:**

```bash
docker compose up -d
uv run python scripts/normalize_dates.py
```

**2. Open the frontend:** `http://localhost:8080`

**3. Upload the dataset:**
- Go to the **Datasets** tab
- Upload `input/haiku-4-5/splits/eval.jsonl` as the dataset

**4. Upload the inference results:**
- Go to the **Leaderboard** tab → Upload run
- Upload any `.xlsx` file from the `evaluations/` folder
- Select the dataset you just uploaded

The leaderboard will show pass/fail/empty breakdown by model, difficulty, and persona.

---

### Option D — View existing evaluation results

All past results are already in the `evaluations/` folder. Each run has a `.xlsx` file and an `_eval/` folder with the detailed breakdown.

To re-run evaluation on any existing file:

```bash
docker compose up -d
uv run python scripts/normalize_dates.py
uv run synth evaluate --input evaluations/<file>.xlsx
```

To view the leaderboard visually, open `http://localhost:8080` after starting services.

---

## Google Colab Environment

**Runtime**: A100 GPU with High RAM  
To select: Runtime → Change runtime type → A100 GPU + High RAM

Each notebook installs its own dependencies in the first cell — no manual setup needed in Colab.

---

## Dataset — How It Was Built

### 1. Source database

PostgreSQL manufacturing database with 4 tables:

| Table | Description | Rows |
|-------|-------------|------|
| `newshiftstats` | Shift-level OEE metrics per machine per shift | 130 |
| `recipestats` | Recipe-level metrics per machine per recipe | 100 |
| `reelchange` | Reel change events per shift | 135 |
| `reelstatistics` | Reel-level paper consumption stats | 100 |

Customers (newshiftstats/recipestats): Arab Eastern Co., BELAMIONIX D.O.O., Celtex  
Customers (reelchange): Blow Chem Ind. Ltd., CARDINAL TISSUE LLC  
Customers (reelstatistics): Cartiere Carrara S.p.A.  
Machines: REW (Rewinder), LS1 (Logsaw), WR1 (Wrapper), BU1 (Bundler), F_LS1 (Folding Logsaw)  
Date range: April 2025 – April 2026

### 2. Synthetic question + SQL generation

6 user personas (customer_analyst, production_manager, quality_specialist, reel_operator, line_supervisor, maintenance_engineer) × 3 difficulty levels:

```bash
uv run synth generate --n-easy 155 --n-medium 205 --n-hard 140
```

The generator calls an LLM (Claude haiku-4-5 used for the active dataset) to produce question + SQL pairs. Each pair goes through 2-layer validation:
- **Auto-validation**: SQL executes against live DB without error
- **LLM scoring**: Claude scores semantic correctness (min 4.0/5.0 to pass)

### 3. Training data format

Each example is stored in ChatML format. The assistant turn contains chain-of-thought reasoning followed by the SQL:

```
<think>
step-by-step reasoning: which tables, which columns, how to handle dates and joins
</think>
<sql>
SELECT ...
</sql>
```

### 4. Dataset v1 (active)

Generated by `claude-haiku-4-5`. All 1000 examples verified against live PostgreSQL (1000/1000 PASS).

| Split | Examples |
|-------|----------|
| Train | 859 |
| Eval  | 141 |

Files: `input/haiku-4-5/splits/train.jsonl`, `input/haiku-4-5/splits/eval.jsonl`  
Upload both to Colab before running any training notebook.

---

## Training Pipeline

### Step 1 — SFT (Supervised Fine-Tuning)

Notebook: `notebooks/sft/with_thinking/sft_training_text2sql_with_thinking.ipynb`

Key config (current best):
- Base model: `unsloth/Qwen3-4B`
- LoRA rank: 64, alpha: 64, RSLoRA: True
- Epochs: 3, LR: 3e-5, batch size: 4, grad accum: 2
- `load_in_4bit=True`, `MAX_SEQ_LENGTH=4096`
- Adapter pushed to HuggingFace Hub after training

### Step 2 — GRPO (Reward-based fine-tuning)

Notebook: `notebooks/grpo/with_thinking/grpo_training_text2sql_with_thinking.ipynb`

Starts from the SFT adapter. Uses 3 reward functions:

| Reward | Condition | Points |
|--------|-----------|--------|
| `format_reward` | `</think>` present exactly once | +0.5 |
| | `<sql>` present exactly once | +0.5 |
| | `</sql>` present exactly once | +0.5 |
| | marker missing or duplicated | −0.5 each |
| `sql_reward` | `<sql>…</sql>` tags present | +1.0 |
| | SQL executes without error | +2.0 |
| | SQL returns rows > 0 | +2.0 |
| | SQL error | −1.0 |
| | no SQL extracted | −2.0 |
| `gold_sql_reward` | result identical to gold SQL | +3.0 |
| | same rows, different order | +1.5 |
| | SQL runs but result differs (v1/v2 only) | +1.0 |
| | SQL runs but result differs (v3) | 0.0 |
| | SQL fails or no SQL | 0.0 |
| **Max total** | | **+9.5** |

Key config:
- `num_train_epochs=1`, `num_generations=4`
- `per_device_train_batch_size=4`, `gradient_accumulation_steps=4`
- `load_in_16bit=True`, `fast_inference=True` (vLLM + CUDA graphs)
- PostgreSQL runs locally inside Colab (pg_restore from `database/v1/manufact_data.sql`)
- Adapter pushed to HuggingFace Hub after training

### Step 3 — Inference

Notebook: `notebooks/grpo/with_thinking/grpo_inference_text2sql_with_thinking.ipynb`

Set `SFT_ADAPTER_REPO` + `GRPO_ADAPTER_REPO` — the notebook automatically merges both adapters (base → SFT merge → GRPO merge) before loading vLLM. Outputs a `.xlsx` file for evaluation.

### Step 4 — Evaluate locally

Download the `.xlsx` from Colab, place it in `evaluations/`, then run:

```bash
uv run synth evaluate --input evaluations/<file>.xlsx
```

---

## Model Versions (HuggingFace)

All adapters at `kazisohrab/` on HuggingFace Hub:

### SFT with thinking

| Adapter | Pass Rate | Notes |
|---------|-----------|-------|
| `qwen3-0.6b-text2sql-sft` | 51.8% | LoRA r=64, 2 epochs |
| `qwen3-1.7b-text2sql-sft` | 67.4% | LoRA r=64, 2 epochs |
| `qwen3-4b-text2sql-sft-v4` | 79.4% | LoRA r=64, 3 epochs — SFT base for GRPO v2/v3 |

### SFT without thinking (SQL-only)

| Adapter | Pass Rate | Notes |
|---------|-----------|-------|
| `qwen3-0.6b-text2sql-sft-sqlonly` | 47.5% | LoRA r=64, 2 epochs |
| `qwen3-1.7b-text2sql-sft-nothink` | 57.4% | LoRA r=64, 2 epochs |
| `qwen3-4b-text2sql-sft-nothink` | 54.6% | LoRA r=64, 3 epochs |

### GRPO (best results)

| Adapter | Pass Rate | Notes |
|---------|-----------|-------|
| `qwen3-0.6b-text2sql-grpo-v1` | 56.7% | GRPO from sft |
| `qwen3-1.7b-text2sql-grpo-v1` | 82.3% | GRPO from sft |
| `qwen3-4b-text2sql-grpo-v2` | 87.2% | GRPO from sft-v4 |
| `qwen3-4b-text2sql-grpo-v3` | **92.9%** | **Best overall — GRPO from sft-v4 + grpo-v2 merged** |

---

## Key Commands Reference

```bash
# Every session — start services and normalize dates
docker compose up -d
uv run python scripts/normalize_dates.py

# Generate new synthetic queries
uv run synth generate --n-easy 155 --n-medium 205 --n-hard 140

# Validate train + eval SQL against the live DB (checks both in one run)
uv run python scripts/check_train_sql.py --model haiku-4-5

# Evaluate inference results
uv run synth evaluate --input evaluations/<file>.xlsx
```
