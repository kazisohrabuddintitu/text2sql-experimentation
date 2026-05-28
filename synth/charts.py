"""Generate comparison charts from evaluation README.md files."""

import re
from pathlib import Path
from dataclasses import dataclass, field

import matplotlib.pyplot as plt
import matplotlib
import numpy as np

matplotlib.use("Agg")

# -- Valmet brand palette + complementary colors --
VALMET = {
    "dark":  "#4C4D4F",   # testo / elementi principali
    "green": "#68AA52",   # accento positivo
    "light": "#D7D7D7",   # secondario / sfondo
}

# Complementary colors (professional, Valmet-compatible)
_BLUE   = "#5B9BD5"   # acciaio / metrica secondaria
_AMBER  = "#D4A843"   # attenzione / livello medio
_CORAL  = "#C75B5B"   # negativo / errori / hard
_TEAL   = "#3A9A8C"   # alternativo
_MID_GREY = "#9A9B9D"

# Overview chart
COLOR_PASS   = VALMET["green"]   # verde = metrica principale
COLOR_EXEC   = _BLUE             # blu = eseguibilita
COLOR_FORMAT = _AMBER            # ambra = formato

# Difficulty chart
COLOR_EASY   = VALMET["green"]   # verde = facile
COLOR_MEDIUM = _AMBER            # ambra = medio
COLOR_HARD   = _CORAL            # rosso = difficile

# Error chart
ERROR_COLORS = {
    "column_hallucination": _CORAL,           # rosso = errore piu grave
    "table_error":          _AMBER,           # ambra
    "syntax_error":         _BLUE,            # blu
    "other":                _MID_GREY,        # grigio
}

# Italian month abbreviations
_MONTHS_IT = ["", "gen", "feb", "mar", "apr", "mag", "giu",
              "lug", "ago", "set", "ott", "nov", "dic"]

# Persona display names
_PERSONA_LABELS = {
    "customer_analyst": "Customer Analyst",
    "line_supervisor": "Line Supervisor",
    "maintenance_engineer": "Maintenance Engineer",
    "production_manager": "Production Manager",
    "quality_specialist": "Quality Specialist",
    "reel_operator": "Reel Operator",
}

# -- Global style --
plt.rcParams.update({
    "figure.facecolor":  "white",
    "axes.facecolor":    "white",
    "axes.edgecolor":    VALMET["light"],
    "axes.grid":         True,
    "axes.axisbelow":    True,
    "grid.color":        "#EBEBEB",
    "grid.linewidth":    0.6,
    "grid.alpha":        0.8,
    "font.family":       "sans-serif",
    "font.size":         11,
    "axes.titlesize":    14,
    "axes.titleweight":  "bold",
    "axes.labelsize":    11,
    "axes.labelcolor":   VALMET["dark"],
    "xtick.labelsize":   9,
    "ytick.labelsize":   9,
    "xtick.color":       VALMET["dark"],
    "ytick.color":       VALMET["dark"],
    "text.color":        VALMET["dark"],
    "legend.fontsize":   9,
    "legend.framealpha":  0.9,
    "axes.spines.top":   False,
    "axes.spines.right": False,
})


def _is_dark(hex_color: str) -> bool:
    """Check if a hex color is dark (for choosing contrasting text)."""
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return luminance < 0.6


def _bar_labels(ax, bars, fmt="{:.1f}", fontsize=8, offset=1.5, bold=False):
    """Add value labels on top of bar patches."""
    weight = "bold" if bold else "normal"
    for bar in bars:
        h = bar.get_height()
        if h > 0:
            ax.text(
                bar.get_x() + bar.get_width() / 2, h + offset,
                fmt.format(h), ha="center", va="bottom",
                fontsize=fontsize, fontweight=weight, color=VALMET["dark"],
            )


@dataclass
class EvalResult:
    name: str
    model: str = ""
    few_shot: int = 0
    eval_samples: int = 0
    # Overall
    format_rate: float = 0.0
    exec_rate: float = 0.0
    pass_rate: float = 0.0
    empty: int = 0
    fail: int = 0
    # By difficulty
    diff_pass: dict = field(default_factory=dict)
    diff_exec: dict = field(default_factory=dict)
    # By persona
    persona_pass: dict = field(default_factory=dict)
    persona_exec: dict = field(default_factory=dict)
    # Errors
    errors: dict = field(default_factory=dict)


def parse_readme(path: Path) -> EvalResult:
    """Parse an evaluation README.md into an EvalResult."""
    text = path.read_text()
    name = path.parent.name.replace("_eval", "")

    result = EvalResult(name=name)

    m = re.search(r"\*\*Model\*\*:\s*(.+)", text)
    if m:
        result.model = m.group(1).strip()

    m = re.search(r"\*\*Few-shot\*\*:\s*(\d+)", text)
    if m:
        result.few_shot = int(m.group(1))

    m = re.search(r"\*\*Eval samples\*\*:\s*(\d+)", text)
    if m:
        result.eval_samples = int(m.group(1))

    m = re.search(r"Correct format.*?\((\d+\.?\d*)%\)", text)
    if m:
        result.format_rate = float(m.group(1))

    m = re.search(r"SQL executable.*?\((\d+\.?\d*)%\)", text)
    if m:
        result.exec_rate = float(m.group(1))

    m = re.search(r"With results \(PASS\).*?\((\d+\.?\d*)%\)", text)
    if m:
        result.pass_rate = float(m.group(1))

    m = re.search(r"Empty results\s*\|\s*(\d+)", text)
    if m:
        result.empty = int(m.group(1))

    m = re.search(r"SQL errors \(FAIL\)\s*\|\s*(\d+)", text)
    if m:
        result.fail = int(m.group(1))

    diff_pattern = re.compile(
        r"\|\s*(easy|medium|hard)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*([\d.]+)%\s*\|\s*([\d.]+)%\s*\|"
    )
    for m in diff_pattern.finditer(text):
        diff = m.group(1)
        result.diff_exec[diff] = float(m.group(5))
        result.diff_pass[diff] = float(m.group(6))

    persona_pattern = re.compile(
        r"\|\s*(\w+)\s*\|\s*(\d+)\s*\|\s*([\d.]+)%\s*\|\s*([\d.]+)%\s*\|"
    )
    persona_section = text.split("## By Persona")[-1].split("##")[0] if "## By Persona" in text else ""
    for m in persona_pattern.finditer(persona_section):
        persona = m.group(1)
        if persona in ("Persona", "Total"):
            continue
        result.persona_pass[persona] = float(m.group(3))
        result.persona_exec[persona] = float(m.group(4))

    error_section = text.split("## Errors")[-1] if "## Errors" in text else ""
    error_pattern = re.compile(r"\|\s*(\w+)\s*\|\s*(\d+)\s*\|")
    for m in error_pattern.finditer(error_section):
        etype = m.group(1)
        if etype in ("Type", "Count"):
            continue
        result.errors[etype] = int(m.group(2))

    return result


def _sort_key(e: EvalResult) -> tuple:
    """Sort evals by model size, then training technique complexity."""
    size_m = re.search(r"(\d+\.?\d*)[Bb]", e.name, re.IGNORECASE)
    size = float(size_m.group(1)) if size_m else 0.0
    nl = e.name.lower()
    if "baseline" in nl:
        technique = 0
    elif "finetuned" in nl:
        technique = 1
    elif "grpo-claude" in nl or "grpo_claude" in nl:
        technique = 3
    elif "grpo" in nl:
        technique = 2
    else:
        technique = 4
    return (size, technique)


def load_evals(eval_dir: Path) -> list[EvalResult]:
    """Load all evaluations from a directory, sorted by model size then technique."""
    results = []
    for readme in sorted(eval_dir.glob("*_eval/README.md")):
        results.append(parse_readme(readme))
    results.sort(key=_sort_key)
    return results


# Map specific eval folder names to descriptive labels.
# Entries here override the automatic logic in _friendly_name.
_NAME_OVERRIDES = {
    "qwen3-1.7b-text2sql_grpo-claude_0shot_float16_20260404":
        "Qwen 1.7B \u2014 Rinforzo Claude (4 epoche)",
    "qwen3-1.7b-text2sql_grpo-claude_0shot_float16_20260405":
        "Qwen 1.7B \u2014 Rinforzo Claude (1 epoca)",
}


def _friendly_name(name: str) -> str:
    """Create human-readable label from eval folder name."""
    if name in _NAME_OVERRIDES:
        return _NAME_OVERRIDES[name]

    # Extract model size
    size_m = re.search(r"(\d+\.?\d*)[Bb]", name, re.IGNORECASE)
    size = size_m.group(1) + "B" if size_m else ""

    nl = name.lower()

    if "grpo-claude" in nl or "grpo_claude" in nl:
        tech = "Rinforzo guidato da Claude"
    elif "grpo" in nl:
        tech = "Rinforzo (GRPO)"
    elif "finetuned" in nl:
        tech = "Addestramento base"
    elif "baseline" in nl:
        tech = "Non addestrato (3 es.)" if "3shot" in nl else "Non addestrato"
    else:
        tech = name

    prefix = f"Qwen {size} \u2014 " if size else ""
    return f"{prefix}{tech}"


def chart_overview(evals: list[EvalResult], output: Path):
    """Bar chart: pass/exec/format rate per run."""
    names = [_friendly_name(e.name) for e in evals]
    pass_rates = [e.pass_rate for e in evals]
    exec_rates = [e.exec_rate for e in evals]
    format_rates = [e.format_rate for e in evals]

    x = np.arange(len(names))
    width = 0.24

    fig, ax = plt.subplots(figsize=(max(10, len(names) * 1.8), 6))
    b1 = ax.bar(x - width, pass_rates, width, label="Pass %", color=COLOR_PASS, edgecolor="white", linewidth=0.5)
    b2 = ax.bar(x, exec_rates, width, label="Exec %", color=COLOR_EXEC, edgecolor="white", linewidth=0.5)
    b3 = ax.bar(x + width, format_rates, width, label="Format %", color=COLOR_FORMAT, edgecolor="white", linewidth=0.5)

    _bar_labels(ax, b1, fmt="{:.1f}%", bold=True)
    _bar_labels(ax, b2, fmt="{:.1f}%")
    _bar_labels(ax, b3, fmt="{:.0f}%")

    ax.set_ylabel("Rate (%)")
    ax.set_title("Evaluation Overview")
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=40, ha="right")
    ax.legend(loc="upper left", frameon=True)
    ax.set_ylim(0, 115)

    fig.tight_layout()
    fig.savefig(output, dpi=150, bbox_inches="tight")
    plt.close(fig)


def chart_difficulty(evals: list[EvalResult], output: Path):
    """Grouped bar: pass rate by difficulty per run."""
    evals = [e for e in evals if e.diff_pass]
    if not evals:
        return

    names = [_friendly_name(e.name) for e in evals]
    difficulties = ["easy", "medium", "hard"]
    diff_colors = [COLOR_EASY, COLOR_MEDIUM, COLOR_HARD]

    x = np.arange(len(names))
    width = 0.24

    fig, ax = plt.subplots(figsize=(max(10, len(names) * 1.8), 6))
    for i, (diff, color) in enumerate(zip(difficulties, diff_colors)):
        values = [e.diff_pass.get(diff, 0) for e in evals]
        bars = ax.bar(x + (i - 1) * width, values, width, label=diff.capitalize(),
                       color=color, edgecolor="white", linewidth=0.5)
        _bar_labels(ax, bars, fmt="{:.0f}%", fontsize=7)

    ax.set_ylabel("Pass Rate (%)")
    ax.set_title("Pass Rate by Difficulty")
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=40, ha="right")
    ax.legend(frameon=True)
    ax.set_ylim(0, 115)

    fig.tight_layout()
    fig.savefig(output, dpi=150, bbox_inches="tight")
    plt.close(fig)


def chart_persona_heatmap(evals: list[EvalResult], output: Path):
    """Heatmap: persona x model pass rate."""
    evals = [e for e in evals if e.persona_pass]
    if not evals:
        return

    names = [_friendly_name(e.name) for e in evals]
    all_personas = sorted(set(p for e in evals for p in e.persona_pass))
    persona_labels = [_PERSONA_LABELS.get(p, p) for p in all_personas]

    matrix = np.array([
        [e.persona_pass.get(persona, 0) for e in evals]
        for persona in all_personas
    ])

    fig, ax = plt.subplots(figsize=(max(8, len(names) * 1.5), max(4, len(all_personas) * 0.7)))

    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("valmet", [
        _CORAL, _AMBER, VALMET["green"]
    ])
    im = ax.imshow(matrix, cmap=cmap, aspect="auto", vmin=0, vmax=100)

    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names, rotation=40, ha="right")
    ax.set_yticks(range(len(all_personas)))
    ax.set_yticklabels(persona_labels)
    ax.tick_params(length=0)
    ax.grid(False)

    for i in range(len(all_personas)):
        for j in range(len(names)):
            val = matrix[i, j]
            color = "white" if val < 30 or val > 70 else VALMET["dark"]
            ax.text(j, i, f"{val:.0f}%", ha="center", va="center",
                    fontsize=9, fontweight="bold", color=color)

    ax.set_title("Pass Rate by Persona")
    fig.colorbar(im, ax=ax, label="Pass %", shrink=0.8, pad=0.02)

    fig.tight_layout()
    fig.savefig(output, dpi=150, bbox_inches="tight")
    plt.close(fig)


def chart_errors(evals: list[EvalResult], output: Path):
    """Stacked bar: error types per run."""
    evals = [e for e in evals if e.errors]
    if not evals:
        return

    names = [_friendly_name(e.name) for e in evals]
    all_error_types = sorted(set(t for e in evals for t in e.errors))

    fig, ax = plt.subplots(figsize=(max(10, len(names) * 1.8), 6))

    bottom = np.zeros(len(names))
    for etype in all_error_types:
        values = np.array([e.errors.get(etype, 0) for e in evals], dtype=float)
        color = ERROR_COLORS.get(etype, _MID_GREY)
        bars = ax.bar(range(len(names)), values, bottom=bottom, label=etype,
                       color=color, edgecolor="white", linewidth=0.5)

        text_color = "white" if _is_dark(color) else VALMET["dark"]
        for j, (bar, v) in enumerate(zip(bars, values)):
            if v > 0:
                ax.text(bar.get_x() + bar.get_width() / 2,
                        bottom[j] + v / 2,
                        f"{int(v)}", ha="center", va="center",
                        fontsize=8, fontweight="bold", color=text_color)
        bottom += values

    for j, total in enumerate(bottom):
        if total > 0:
            ax.text(j, total + 0.5, f"{int(total)}", ha="center", va="bottom",
                    fontsize=9, fontweight="bold", color=VALMET["dark"])

    ax.set_ylabel("Error Count")
    ax.set_title("Error Breakdown by Type")
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names, rotation=40, ha="right")
    ax.legend(loc="upper right", frameon=True)

    fig.tight_layout()
    fig.savefig(output, dpi=150, bbox_inches="tight")
    plt.close(fig)


def chart_scaling(evals: list[EvalResult], output: Path):
    """Line chart: pass rate by model size (if multiple sizes exist)."""
    size_pattern = re.compile(r"(\d+\.?\d*)[Bb]")
    sized_evals = []
    for e in evals:
        m = size_pattern.search(e.name)
        if m:
            size = float(m.group(1))
            sized_evals.append((size, e))

    if len(sized_evals) < 2:
        return

    groups = {}
    for size, e in sized_evals:
        name_lower = e.name.lower()
        if "grpo" in name_lower:
            group = "Rinforzo (GRPO)"
        elif "finetuned" in name_lower:
            group = "Addestramento base"
        elif "baseline" in name_lower and "3shot" in name_lower:
            group = "Non addestrato (3 es.)"
        elif "baseline" in name_lower:
            group = "Non addestrato"
        else:
            group = "Altro"
        groups.setdefault(group, []).append((size, e))

    group_colors = {
        "Non addestrato":         _MID_GREY,
        "Non addestrato (3 es.)": _TEAL,
        "Addestramento base":     _BLUE,
        "Rinforzo (GRPO)":        VALMET["green"],
        "Altro":                  VALMET["dark"],
    }

    fig, ax = plt.subplots(figsize=(10, 6))

    for group, items in sorted(groups.items()):
        items.sort(key=lambda x: x[0])
        sizes = [s for s, _ in items]
        rates = [e.pass_rate for _, e in items]
        color = group_colors.get(group, _MID_GREY)
        ax.plot(sizes, rates, "o-", label=group, color=color,
                linewidth=2.5, markersize=9, markeredgecolor="white", markeredgewidth=1.5)

        for s, r in zip(sizes, rates):
            ax.annotate(f"{r:.1f}%", (s, r), textcoords="offset points",
                       xytext=(0, 10), ha="center", fontsize=9, fontweight="bold",
                       color=color)

    ax.set_xlabel("Model Size (B params)")
    ax.set_ylabel("Pass Rate (%)")
    ax.set_title("Pass Rate vs Model Size")
    ax.legend(frameon=True)
    ax.set_ylim(0, 105)

    fig.tight_layout()
    fig.savefig(output, dpi=150, bbox_inches="tight")
    plt.close(fig)


def generate_all(eval_dir: Path, output_dir: Path | None = None, baseline_dir: Path | None = None):
    """Generate all charts for a given eval directory."""
    evals = load_evals(eval_dir)
    if not evals:
        print(f"No evaluations found in {eval_dir}")
        return

    if output_dir is None:
        output_dir = eval_dir

    output_dir.mkdir(parents=True, exist_ok=True)

    # For overview, optionally prepend baseline 0-shot evals
    overview_evals = evals
    if baseline_dir:
        baselines = [
            e for e in load_evals(baseline_dir)
            if "baseline" in e.name.lower() and "0shot" in e.name.lower()
        ]
        overview_evals = baselines + evals

    chart_overview(overview_evals, output_dir / "chart_overview.png")
    print(f"  chart_overview.png ({len(overview_evals)} runs)")

    chart_difficulty(evals, output_dir / "chart_difficulty.png")
    print(f"  chart_difficulty.png")

    chart_persona_heatmap(evals, output_dir / "chart_persona_heatmap.png")
    print(f"  chart_persona_heatmap.png")

    chart_errors(evals, output_dir / "chart_errors.png")
    print(f"  chart_errors.png")

    chart_scaling(evals, output_dir / "chart_scaling.png")
    print(f"  chart_scaling.png")

    return evals
