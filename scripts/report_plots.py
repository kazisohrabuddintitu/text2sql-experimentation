"""Generate benchmark plots for docs/REPORT.md.

Run: uv run python scripts/report_plots.py
Output: docs/figures/*.png
"""
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import seaborn as sns
import numpy as np

EVAL_DIR = Path("evaluations")
OUT_DIR = Path("docs/figures")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Dataset catalogue
# ---------------------------------------------------------------------------

RUNS = [
    # (file_stem, label, size, technique)
    ("baseline-Qwen3-0.6B-no-think_20260511_1223",  "0.6B Baseline (no-think)", "0.6B", "Baseline no-think"),
    ("baseline-Qwen3-1.7B-no-think_20260511_1235",  "1.7B Baseline (no-think)", "1.7B", "Baseline no-think"),
    ("baseline-Qwen3-4B-no-think_20260511_1237",    "4B Baseline (no-think)",   "4B",   "Baseline no-think"),
    ("baseline-Qwen3-0.6B_20260511_1222",           "0.6B Baseline",     "0.6B", "Baseline"),
    ("baseline-Qwen3-1.7B_20260511_1236",           "1.7B Baseline",     "1.7B", "Baseline"),
    ("baseline-Qwen3-4B_20260511_1240",             "4B Baseline",       "4B",   "Baseline"),
    ("qwen3-0.6b-text2sql-sft_20260506_1102",       "0.6B SFT",          "0.6B", "SFT"),
    ("qwen3-1.7b-text2sql-sft_20260506_1224",       "1.7B SFT",          "1.7B", "SFT"),
    ("qwen3-4b-text2sql-sft-v4_20260511_1343",      "4B SFT",            "4B",   "SFT"),
    ("qwen3-0.6b-text2sql-sft-sqlonly_20260506_1429", "0.6B SFT (no-think)", "0.6B", "SFT no-think"),
    ("qwen3-1.7b-text2sql-sft-nothink_20260511_1401", "1.7B SFT (no-think)", "1.7B", "SFT no-think"),
    ("qwen3-4b-text2sql-sft-nothink_20260511_1408", "4B SFT (no-think)", "4B",   "SFT no-think"),
    ("qwen3-0.6b-text2sql-grpo-v1_20260512_1213",   "0.6B GRPO v1",      "0.6B", "GRPO v1"),
    ("qwen3-1.7b-text2sql-grpo-v1_20260512_1224",   "1.7B GRPO v1",      "1.7B", "GRPO v1"),
    ("qwen3-4b-text2sql-grpo-v2_20260508_1345",     "4B GRPO v2",        "4B",   "GRPO v2"),
    ("qwen3-4b-text2sql-grpo-v3_20260512_2112",     "4B GRPO v3",        "4B",   "GRPO v3"),
]

TECHNIQUE_ORDER = ["Baseline no-think", "Baseline", "SFT no-think", "SFT", "GRPO v1", "GRPO v2", "GRPO v3"]
SIZE_ORDER = ["0.6B", "1.7B", "4B"]

PALETTE = {
    "Baseline no-think": "#bdbdbd",
    "Baseline":          "#757575",
    "SFT no-think":      "#ffb74d",
    "SFT":               "#ff7043",
    "GRPO v1":           "#26c6da",
    "GRPO v2":           "#7e57c2",
    "GRPO v3":           "#43a047",
}

SIZE_COLORS = {"0.6B": "#ef9a9a", "1.7B": "#ffcc80", "4B": "#a5d6a7"}


def load_all() -> dict[str, pd.DataFrame]:
    frames = {}
    for stem, label, size, technique in RUNS:
        # Evaluated files live in <stem>_eval/<stem>_eval.xlsx
        path = EVAL_DIR / f"{stem}_eval" / f"{stem}_eval.xlsx"
        if path.exists():
            df = pd.read_excel(path)
            # Normalise: NO_SQL (baseline) → EMPTY
            if "status" in df.columns:
                df["status"] = df["status"].replace("NO_SQL", "EMPTY")
            df["_label"] = label
            df["_size"] = size
            df["_technique"] = technique
            frames[label] = df
    return frames


def pass_rate(df: pd.DataFrame) -> float:
    return (df["status"] == "PASS").mean() * 100


# ---------------------------------------------------------------------------
# Plot 1 — Pass rate per model × technique (bar chart)
# ---------------------------------------------------------------------------

def plot_pass_rate_by_technique(frames: dict[str, pd.DataFrame]) -> None:
    run_map = {t[1]: (t[2], t[3]) for t in RUNS}
    rows = []
    for label, df in frames.items():
        size, technique = run_map[label]
        rows.append({"Size": size, "Technique": technique, "Pass Rate": pass_rate(df)})

    data = pd.DataFrame(rows)

    fig, ax = plt.subplots(figsize=(13, 5))
    x = np.arange(len(SIZE_ORDER))
    width = 0.12
    legend_added = set()

    for j, s in enumerate(SIZE_ORDER):
        size_data = data[data["Size"] == s]
        techs = [t for t in TECHNIQUE_ORDER if len(size_data[size_data["Technique"] == t]) > 0]
        n = len(techs)
        offsets = np.linspace(-(n - 1) / 2, (n - 1) / 2, n) * width
        for i, tech in enumerate(techs):
            val = size_data[size_data["Technique"] == tech]["Pass Rate"].values[0]
            kwargs = {"color": PALETTE[tech], "zorder": 3}
            if tech not in legend_added:
                kwargs["label"] = tech
                legend_added.add(tech)
            bar = ax.bar(x[j] + offsets[i], val, width, **kwargs)
            ax.text(bar[0].get_x() + bar[0].get_width() / 2, bar[0].get_height() + 0.8,
                    f"{val:.0f}%", ha="center", va="bottom", fontsize=7.5)

    ax.set_xticks(x)
    ax.set_xticklabels(SIZE_ORDER, fontsize=12)
    ax.set_ylabel("Pass Rate (%)", fontsize=11)
    ax.set_title("Pass Rate by Model Size and Training Technique", fontsize=13, fontweight="bold")
    ax.set_ylim(0, 100)
    ax.yaxis.grid(True, linestyle="--", alpha=0.5, zorder=0)
    ax.set_axisbelow(True)
    ax.legend(title="Technique", fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "01_pass_rate_by_technique.png", dpi=150)
    plt.close(fig)
    print("  Saved 01_pass_rate_by_technique.png")


# ---------------------------------------------------------------------------
# Plot 2 — Stacked bar: pass / fail / empty per model (with-thinking only)
# ---------------------------------------------------------------------------

MAIN_RUNS = [
    ("0.6B Baseline (no-think)", "0.6B"),
    ("0.6B Baseline",            "0.6B"),
    ("1.7B Baseline (no-think)", "1.7B"),
    ("1.7B Baseline",            "1.7B"),
    ("4B Baseline (no-think)",   "4B"),
    ("4B Baseline",              "4B"),
    ("0.6B SFT",                 "0.6B"),
    ("1.7B SFT",                 "1.7B"),
    ("4B SFT",                   "4B"),
    ("0.6B GRPO v1",             "0.6B"),
    ("1.7B GRPO v1",             "1.7B"),
    ("4B GRPO v2",               "4B"),
    ("4B GRPO v3",               "4B"),
]

def plot_stacked_pass_fail(frames: dict[str, pd.DataFrame]) -> None:
    labels, passes, fails, empties = [], [], [], []
    for label, _ in MAIN_RUNS:
        if label not in frames:
            continue
        df = frames[label]
        n = len(df)
        labels.append(label)
        passes.append((df["status"] == "PASS").sum() / n * 100)
        fails.append((df["status"] == "FAIL").sum() / n * 100)
        empties.append((df["status"] == "EMPTY").sum() / n * 100)

    x = np.arange(len(labels))
    fig, ax = plt.subplots(figsize=(13, 5))

    b1 = ax.bar(x, passes,  color="#43a047", label="PASS",  zorder=3)
    b2 = ax.bar(x, fails,   bottom=passes, color="#e53935", label="FAIL", zorder=3)
    b3 = ax.bar(x, empties, bottom=np.array(passes) + np.array(fails),
                color="#fdd835", label="EMPTY", zorder=3)

    for bar, val in zip(b1, passes):
        if val > 5:
            ax.text(bar.get_x() + bar.get_width() / 2, val / 2,
                    f"{val:.0f}%", ha="center", va="center", fontsize=7.5,
                    color="white", fontweight="bold")

    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=9)
    ax.set_ylabel("Share of 141 queries (%)", fontsize=11)
    ax.set_title("Pass / Fail / Empty Breakdown per Model (with thinking)", fontsize=13, fontweight="bold")
    ax.set_ylim(0, 105)
    ax.yaxis.grid(True, linestyle="--", alpha=0.5, zorder=0)
    ax.set_axisbelow(True)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "02_stacked_pass_fail.png", dpi=150)
    plt.close(fig)
    print("  Saved 02_stacked_pass_fail.png")


# ---------------------------------------------------------------------------
# Plot 3 — Pass rate by difficulty (GRPO models only)
# ---------------------------------------------------------------------------

GRPO_RUNS = ["0.6B GRPO v1", "1.7B GRPO v1", "4B GRPO v2", "4B GRPO v3"]
DIFF_ORDER = ["easy", "medium", "hard"]
DIFF_COLORS = {"easy": "#81c784", "medium": "#ffb74d", "hard": "#e57373"}

def plot_difficulty(frames: dict[str, pd.DataFrame]) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    x = np.arange(len(GRPO_RUNS))
    width = 0.25
    offsets = [-width, 0, width]

    for i, diff in enumerate(DIFF_ORDER):
        values = []
        for label in GRPO_RUNS:
            if label not in frames:
                values.append(0)
                continue
            df = frames[label]
            sub = df[df["difficulty"] == diff]
            values.append((sub["status"] == "PASS").mean() * 100)
        bars = ax.bar(x + offsets[i], values, width, label=diff.capitalize(),
                      color=DIFF_COLORS[diff], zorder=3)
        for bar, val in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.8,
                    f"{val:.0f}%", ha="center", va="bottom", fontsize=8)

    ax.set_xticks(x)
    ax.set_xticklabels(GRPO_RUNS, fontsize=11)
    ax.set_ylabel("Pass Rate (%)", fontsize=11)
    ax.set_title("GRPO Pass Rate by Difficulty", fontsize=13, fontweight="bold")
    ax.set_ylim(0, 108)
    ax.yaxis.grid(True, linestyle="--", alpha=0.5, zorder=0)
    ax.set_axisbelow(True)
    ax.legend(title="Difficulty", fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "03_difficulty_grpo.png", dpi=150)
    plt.close(fig)
    print("  Saved 03_difficulty_grpo.png")


# ---------------------------------------------------------------------------
# Plot 4 — Persona heatmap across all with-thinking models
# ---------------------------------------------------------------------------

HEATMAP_RUNS = [
    ("0.6B Baseline (no-think)", "Base no-think\n0.6B"),
    ("0.6B Baseline",            "Baseline\n0.6B"),
    ("1.7B Baseline (no-think)", "Base no-think\n1.7B"),
    ("1.7B Baseline",            "Baseline\n1.7B"),
    ("4B Baseline (no-think)",   "Base no-think\n4B"),
    ("4B Baseline",              "Baseline\n4B"),
    ("0.6B SFT",                 "SFT\n0.6B"),
    ("1.7B SFT",                 "SFT\n1.7B"),
    ("4B SFT",                   "SFT\n4B"),
    ("0.6B GRPO v1",             "GRPO v1\n0.6B"),
    ("1.7B GRPO v1",             "GRPO v1\n1.7B"),
    ("4B GRPO v2",               "GRPO v2\n4B"),
    ("4B GRPO v3",               "GRPO v3\n4B"),
]

PERSONA_ORDER = [
    "customer_analyst", "line_supervisor", "production_manager",
    "reel_operator", "quality_specialist", "maintenance_engineer",
]

def plot_persona_heatmap(frames: dict[str, pd.DataFrame]) -> None:
    col_labels = []
    matrix = []

    for label, col_label in HEATMAP_RUNS:
        if label not in frames:
            continue
        col_labels.append(col_label)
        df = frames[label]
        row = []
        for persona in PERSONA_ORDER:
            sub = df[df["persona"] == persona]
            row.append((sub["status"] == "PASS").mean() * 100 if len(sub) > 0 else np.nan)
        matrix.append(row)

    data = pd.DataFrame(matrix, index=col_labels, columns=[p.replace("_", "\n") for p in PERSONA_ORDER])

    fig, ax = plt.subplots(figsize=(16, 5))
    sns.heatmap(
        data.T, annot=True, fmt=".0f", cmap="RdYlGn",
        vmin=0, vmax=100, linewidths=0.5, linecolor="white",
        ax=ax, annot_kws={"size": 8}, cbar_kws={"label": "Pass Rate (%)"},
    )
    ax.set_title("Pass Rate by Persona and Model", fontsize=13, fontweight="bold")
    ax.set_xlabel("")
    ax.set_ylabel("")
    ax.tick_params(axis="x", labelsize=8)
    ax.tick_params(axis="y", labelsize=8, rotation=0)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "04_persona_heatmap.png", dpi=150)
    plt.close(fig)
    print("  Saved 04_persona_heatmap.png")


# ---------------------------------------------------------------------------
# Plot 5 — Thinking vs no-thinking comparison
# ---------------------------------------------------------------------------

THINK_PAIRS = [
    ("0.6B SFT (no-think)", "0.6B SFT", "0.6B"),
    ("1.7B SFT (no-think)", "1.7B SFT", "1.7B"),
    ("4B SFT (no-think)",   "4B SFT",   "4B"),
]

def plot_thinking_impact(frames: dict[str, pd.DataFrame]) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    x = np.arange(len(THINK_PAIRS))
    width = 0.35

    nothink_vals = [pass_rate(frames[nt]) if nt in frames else 0 for nt, _, _ in THINK_PAIRS]
    think_vals   = [pass_rate(frames[t])  if t  in frames else 0 for _, t, _ in THINK_PAIRS]
    size_labels  = [s for _, _, s in THINK_PAIRS]

    b1 = ax.bar(x - width / 2, nothink_vals, width, label="SFT (no thinking)", color="#90caf9", zorder=3)
    b2 = ax.bar(x + width / 2, think_vals,   width, label="SFT (with thinking)", color="#1565c0", zorder=3)

    for bar, val in zip(b1, nothink_vals):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.8,
                f"{val:.0f}%", ha="center", va="bottom", fontsize=9)
    for bar, val in zip(b2, think_vals):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.8,
                f"{val:.0f}%", ha="center", va="bottom", fontsize=9)

    ax.set_xticks(x)
    ax.set_xticklabels(size_labels, fontsize=12)
    ax.set_ylabel("Pass Rate (%)", fontsize=11)
    ax.set_title("Impact of Chain-of-Thought Thinking on SFT Performance", fontsize=13, fontweight="bold")
    ax.set_ylim(0, 90)
    ax.yaxis.grid(True, linestyle="--", alpha=0.5, zorder=0)
    ax.set_axisbelow(True)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "05_thinking_impact.png", dpi=150)
    plt.close(fig)
    print("  Saved 05_thinking_impact.png")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Loading eval files...")
    frames = load_all()
    print(f"  Loaded {len(frames)} runs: {list(frames.keys())}")

    print("Generating plots...")
    plot_pass_rate_by_technique(frames)
    plot_stacked_pass_fail(frames)
    plot_difficulty(frames)
    plot_persona_heatmap(frames)
    plot_thinking_impact(frames)

    print(f"\nAll figures saved to {OUT_DIR}/")
