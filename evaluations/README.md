# Evaluations

Each `.xlsx` file is an inference result from a fine-tuned model. The corresponding `_eval/` folder contains the detailed evaluation output.

## How to run evaluation

After downloading an inference result `.xlsx` from Colab, run:

```bash
uv run synth evaluate --input evaluations/<file>.xlsx
```

Example:

```bash
uv run synth evaluate --input evaluations/qwen3-4b-text2sql-grpo-v2_20260508_1345.xlsx
```

This will:
1. Extract SQL from the `raw_output` column (`<sql>` tags or ` ```sql ` blocks)
2. Run each SQL against the PostgreSQL database
3. Compare results against the expected SQL
4. Save a detailed report in `evaluations/<file>_eval/`

## Requirements

Make sure the database is running and dates are normalized before evaluating:

```bash
docker compose up -d
uv run python scripts/normalize_dates.py
```

## Results

### Baseline (no fine-tuning)

| File | Model | Thinking | Pass Rate |
|------|-------|----------|-----------|
| `baseline-Qwen3-0.6B_20260511_1222.xlsx` | 0.6B Baseline | ✓ | 6.4% |
| `baseline-Qwen3-1.7B_20260511_1236.xlsx` | 1.7B Baseline | ✓ | 14.2% |
| `baseline-Qwen3-4B_20260511_1240.xlsx` | 4B Baseline | ✓ | 38.3% |
| `baseline-Qwen3-0.6B-no-think_20260511_1223.xlsx` | 0.6B Baseline | ✗ | 0.0% |
| `baseline-Qwen3-1.7B-no-think_20260511_1235.xlsx` | 1.7B Baseline | ✗ | 0.0% |
| `baseline-Qwen3-4B-no-think_20260511_1237.xlsx` | 4B Baseline | ✗ | 0.0% |

### SFT (Supervised Fine-Tuning)

| File | Model | Thinking | Pass Rate |
|------|-------|----------|-----------|
| `qwen3-0.6b-text2sql-sft_20260506_1102.xlsx` | 0.6B SFT | ✓ | 51.8% |
| `qwen3-1.7b-text2sql-sft_20260506_1224.xlsx` | 1.7B SFT | ✓ | 67.4% |
| `qwen3-4b-text2sql-sft-v4_20260511_1343.xlsx` | 4B SFT v4 | ✓ | 79.4% |
| `qwen3-0.6b-text2sql-sft-sqlonly_20260506_1429.xlsx` | 0.6B SFT | ✗ | 47.5% |
| `qwen3-1.7b-text2sql-sft-nothink_20260511_1401.xlsx` | 1.7B SFT | ✗ | 57.4% |
| `qwen3-4b-text2sql-sft-nothink_20260511_1408.xlsx` | 4B SFT | ✗ | 54.6% |

### GRPO (Reward-based fine-tuning)

| File | Model | Thinking | Pass Rate |
|------|-------|----------|-----------|
| `qwen3-0.6b-text2sql-grpo-v1_20260512_1213.xlsx` | 0.6B GRPO v1 | ✓ | 56.7% |
| `qwen3-1.7b-text2sql-grpo-v1_20260512_1224.xlsx` | 1.7B GRPO v1 | ✓ | 82.3% |
| `qwen3-4b-text2sql-grpo-v2_20260508_1345.xlsx` | **4B GRPO v2** | ✓ | **87.2% ← best** |
