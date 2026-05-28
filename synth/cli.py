"""CLI interface for synthetic data generation."""

import json
import logging
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

import typer

# Logging is configured after Console is created (see below)
logging.getLogger("httpx").setLevel(logging.WARNING)


from datetime import date, datetime, time, timedelta

class CustomEncoder(json.JSONEncoder):
    """Handle Decimal, date, datetime, time, timedelta serialization."""
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, (date, datetime)):
            return obj.isoformat()
        if isinstance(obj, time):
            return obj.isoformat()
        if isinstance(obj, timedelta):
            return obj.total_seconds()
        return super().default(obj)
from rich.console import Console
from rich.logging import RichHandler
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.table import Table

from synth.models import Difficulty, GeneratedExample, ValidatedExample
from synth.config import settings

# Shared console for progress bars and logging
console = Console(stderr=True)

# Configure logging with the same console so logs render under progress bars
logging.basicConfig(
    level=logging.INFO,
    format="%(name)s: %(message)s",
    handlers=[RichHandler(console=console, rich_tracebacks=True, show_time=False)],
)

app = typer.Typer(
    name="synth",
    help="Synthetic Text-to-SQL data generation CLI",
)


def model_to_dir(model: str) -> str:
    """Convert a model ID to a short filesystem-safe directory name."""
    import re
    name = re.sub(r"^claude-", "", model)
    name = re.sub(r"-\d{8}$", "", name)
    return name


_SYSTEM_PROMPT = """You are a SQL assistant for a multi-customer tissue paper manufacturing database (PostgreSQL).

Tables:
1. newshiftstats - Shift-level metrics (one row per machine per shift)
   Key columns: machine_id, shift_start, shift_end, "Date", "Recipe", total_runtime, total_downtime,
   total_no_data, runtime_below, runtime_above, "Average_Speed", "Produced_Amount", "Rejected_Amount",
   "Performance[%]", "Quality [%]", "Availability[%]", "OEE[%]",
   "REW_PerforationLenght", "REW_SheetsNumber", "avg_Log_SheetsNumber_REW", "avg_Log_Diameter_REW",
   "avg_Core_Diameter_REW", "avg_CuttingLenght_LSAW", "avg_Lenght_LSAW",
   "avg_RollDiameter_WRAP", "avg_RollLength_WRAP", "avg_PackWidth_BU", "avg_PackDepth_BU",
   "FOLD_Sheet_Lenght", "FOLD_Sheet_Number",
   "Downtime_Info" (JSONB), "Machine", "MachineTypePosition", "JobID",
   "FactoryName", "CustomerName", "CustomerID"

2. recipestats - Recipe-level metrics (one row per machine per recipe per shift)
   Same structure as newshiftstats but per-recipe. "Downtime_Info" is TEXT (not JSONB).

3. reelchange - Reel change events (one row per reel change)
   Key columns: machine_id, shift_start, shift_end, "Date", start_reel_change,
   "UNW_selected", "Starting_previous_reel", "End_previous_reel_(mm)", "Start_new_reel_(mm)",
   "Recipe_before_reelChange", "Recipe_after_reelChange",
   "Reel_Downtime_duration_min", downtime_duration_min, "Duration cluster",
   "MachineTypePosition", "FactoryName", "CustomerName"

4. reelstatistics - Reel statistics (one row per reel per product)
   Key columns: machine_id, shift_start, shift_end, "Date", "Unwinding_start",
   "UNW_selected", "Start_reel_(mm)", "End_reel_(mm)", "Logs_produced",
   "Unwound_paper", "ReelDuration_min", "Product combination",
   "MachineTypePosition", "FactoryName", "CustomerName"

Rules:
- Columns with uppercase/special chars MUST be double-quoted: "OEE[%]", "Produced_Amount", etc.
- Lowercase columns do NOT need quotes: machine_id, shift_start, total_runtime, etc.
- Native types — do NOT use CAST. Columns are already numeric. Use ROUND(value::numeric, 2) for rounding.
- shift_start/shift_end are TIMESTAMP type. "Date" is date type. Use date literals and INTERVAL freely.
  To filter by time of day use EXTRACT(HOUR FROM shift_start). NEVER compare shift_start to a bare time string like '06:00:00' — this will fail. Correct: EXTRACT(HOUR FROM shift_start) >= 6 AND EXTRACT(HOUR FROM shift_start) < 14.
- EXTRACT fields: valid values are YEAR, MONTH, DAY, HOUR, MINUTE, SECOND, EPOCH, WEEK, DOW, DOY. EXTRACT(DATE FROM ...) is INVALID — to get a date from a timestamp use shift_start::date or DATE(shift_start).
- ALWAYS filter by CustomerName, NEVER FactoryName. FactoryName values differ from CustomerName for several customers:
    CustomerName='Customer C'                 FactoryName='Customer C (Europe)'    ← WHERE FactoryName='Customer C' returns 0 rows
    CustomerName='Customer E'    FactoryName='Customer E'  ← WHERE FactoryName='Customer E' returns 0 rows
    CustomerName='Customer F' FactoryName='Customer F' ← WHERE FactoryName='Customer F' returns 0 rows
  Correct: WHERE nss."CustomerName" = 'Customer C'   Wrong: WHERE nss."FactoryName" = 'Customer C'
- UNW_selected column values are 'UNW1' and 'UNW2' (no underscore between UNW and digit).
  Correct: WHERE rc."UNW_selected" IN ('UNW1', 'UNW2')   Wrong: IN ('UNW_1', 'UNW_2') — returns 0 rows.
- Shift start hours in this DB: day=6 or 7, afternoon=14 or 15, night=21, 22, or 23.
  For night shift filter use: EXTRACT(HOUR FROM shift_start) >= 21
  NEVER use >= 18 (too broad) or = 23 (misses 21 and 22).
- "Downtime_Info" on newshiftstats is JSONB — use jsonb_array_elements(), ->>.
  ALWAYS wrap JSONB extraction in parentheses before ANY type cast: (elem->>'field')::numeric, (elem->>'field')::double precision. NEVER write elem->>'field'::type — the :: operator binds tighter than ->> and will silently fail.
  When aliasing JSONB numeric fields in a CTE, cast at definition time: (elem->>'Alarm Duration (min)')::numeric AS alarm_duration_min. If you alias as text first and aggregate later, AVG/SUM will fail with "function avg(text) does not exist".
  JSONB numeric fields (Alarm Duration (min), Alarm Occurrences, Alarm Code) are stored as text — cast before aggregating: AVG((elem->>'Alarm Duration (min)')::numeric), SUM((elem->>'Alarm Occurrences')::numeric). Text label fields like 'Alarms Description' must NEVER be used with AVG/SUM — only GROUP BY or COUNT.
  Alarm Occurrences and Alarm Code are stored as float strings ("1.0") — use FLOOR((elem->>'Alarm Occurrences')::numeric)::integer, never CAST directly to integer.
  On recipestats "Downtime_Info" is plain TEXT — do NOT use JSON functions on it.
- reelchange has no Downtime_Info column. "Unwound_paper" exists only in reelstatistics, not in newshiftstats.
  reelchange has NO production metrics (no Produced_Amount, OEE, FOLD_Sheet_Lenght, etc.) — only reel change event columns listed above.
- GROUP BY: EVERY non-aggregated column in SELECT must appear in GROUP BY. Example: SELECT machine_id, "Machine", AVG("OEE[%]") requires GROUP BY machine_id, "Machine". Missing any column causes an error.
- Table aliases: ALWAYS define aliases in FROM before using them. If you write nss.column you MUST have FROM newshiftstats nss. Never reference an alias that is not declared in FROM.
- CTE ordering: In a WITH clause, each CTE can only reference CTEs defined before it. Never forward-reference a CTE. Column aliases defined inside a CTE (e.g. CASE WHEN ... END AS period) cannot be referenced in WHERE/HAVING of the same query — wrap it in a subquery or CTE first.
- Timestamp arithmetic: subtracting two timestamps gives an INTERVAL, not a number. To get seconds use EXTRACT(EPOCH FROM (shift_end - shift_start)); to get hours divide by 3600. Never cast an INTERVAL directly to numeric.
- Never nest aggregate functions: AVG(SUM(...)) is invalid PostgreSQL. Use a CTE or subquery. Window functions cannot be used inside aggregate functions either.
- STRING_AGG requires text arguments: STRING_AGG("Date", ', ') fails because "Date" is a date type. Always cast non-text columns: STRING_AGG("Date"::text, ', '), STRING_AGG(machine_id::text, ', ').
- Scalar subqueries must return exactly one column: (SELECT a, b, c FROM ...) used inline in SELECT or WHERE is invalid. If you need multiple columns from a subquery, use a CTE or JOIN instead.
- DISTINCT is only valid after SELECT or inside COUNT(DISTINCT ...) and STRING_AGG(DISTINCT ..., sep). Never write NULLIF(DISTINCT ...) or other functions wrapping DISTINCT — it is a syntax error.
- Machine types: REW (Rewinder), LS1 (Logsaw 1), WR1 (Wrapper 1), BU1 (Bundler 1), FOLD (Folding Head).
- Join tables on: machine_id, shift_start, shift_end.
- Return the SQL query inside <sql></sql> tags."""


def _to_chatml(example: dict) -> dict:
    sql = example["sql"]
    if not sql.startswith("<sql>"):
        sql = f"<sql>\n{sql}\n</sql>"
    reasoning = example.get("reasoning")
    if reasoning:
        assistant_content = f"<think>\n{reasoning}\n</think>\n{sql}"
    else:
        assistant_content = sql
    return {
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": example["utterance"]},
            {"role": "assistant", "content": assistant_content},
        ],
        "difficulty": example.get("difficulty"),
        "persona": example.get("persona_id"),
        "need": example.get("need_id"),
    }


def _write_splits(examples: list[dict], train_path: Path, eval_path: Path, eval_ratio: float = 0.15) -> tuple[int, int]:
    """Stratified split + write ChatML format. Returns (n_train, n_eval)."""
    import random
    from collections import defaultdict

    random.shuffle(examples)

    groups = defaultdict(list)
    for ex in examples:
        key = (ex.get("persona_id", ""), ex.get("difficulty", ""))
        groups[key].append(ex)

    train_examples, eval_examples = [], []
    for group in groups.values():
        n_eval = max(1, int(len(group) * eval_ratio))
        eval_examples.extend(group[:n_eval])
        train_examples.extend(group[n_eval:])

    random.shuffle(train_examples)
    random.shuffle(eval_examples)

    train_path.parent.mkdir(parents=True, exist_ok=True)
    with open(train_path, "w") as f:
        for ex in train_examples:
            f.write(json.dumps(_to_chatml(ex), cls=CustomEncoder) + "\n")
    with open(eval_path, "w") as f:
        for ex in eval_examples:
            f.write(json.dumps(_to_chatml(ex), cls=CustomEncoder) + "\n")

    return len(train_examples), len(eval_examples)


@app.command()
def generate(
    n_easy: int = typer.Option(0, help="Number of easy examples (0 to skip)"),
    n_medium: int = typer.Option(0, help="Number of medium examples (0 to skip)"),
    n_hard: int = typer.Option(0, help="Number of hard examples (0 to skip)"),
    n_per_need: int = typer.Option(5, help="Examples per persona/need/difficulty combination"),
    n_negatives: int = typer.Option(0, help="Number of negative examples (0 to skip)"),
    language: str = typer.Option("en", help="Language: en or it"),
    persona: str = typer.Option(None, help="Generate only for specific persona ID"),
    output_dir: Path = typer.Option(None, help="Output directory (default: output/<model>)"),
    resume: Path = typer.Option(None, help="Resume from existing file (append new examples)"),
    model: str = typer.Option(None, help="Model to use for generation (default: claude-haiku-4-5-20251001)"),
):
    """Generate synthetic training examples using need-based personas.

    Each run creates a uniquely timestamped file. Results are saved incrementally.
    Use --resume to continue a previous run.

    Examples:
        synth generate --n-easy 50                    # only easy
        synth generate --n-medium 100 --n-hard 80     # medium + hard
        synth generate --n-easy 167 --n-medium 167 --n-hard 166  # all
        synth generate --n-easy 50 --resume output/raw_easy_20260324_070000.jsonl  # resume
    """
    from anthropic import Anthropic
    from synth.generation import SyntheticGenerator
    from synth.negatives import NegativeGenerator

    # Build target distribution (only include requested difficulties)
    target = {}
    if n_easy > 0:
        target[Difficulty.EASY] = n_easy
    if n_medium > 0:
        target[Difficulty.MEDIUM] = n_medium
    if n_hard > 0:
        target[Difficulty.HARD] = n_hard

    if not target:
        console.print("[red]Error: specify at least one of --n-easy, --n-medium, --n-hard[/red]")
        raise typer.Exit(1)

    total_target = sum(target.values())
    diff_summary = " + ".join(f"{count} {d.value}" for d, count in target.items())

    # Load existing examples if resuming
    existing_examples = []
    if resume:
        if not resume.exists():
            console.print(f"[red]Error: resume file not found: {resume}[/red]")
            raise typer.Exit(1)
        with open(resume) as f:
            for line in f:
                if line.strip():
                    existing_examples.append(GeneratedExample(**json.loads(line)))
        console.print(f"[bold blue]Resuming from {resume}[/bold blue]")
        console.print(f"  Existing: {len(existing_examples)} examples")
    else:
        console.print(f"[bold blue]Synthetic Data Generator (Need-Based)[/bold blue]")

    console.print(f"Target: {diff_summary}")
    console.print(f"Examples per need: {n_per_need}")

    # Initialize
    client = Anthropic()
    generator = SyntheticGenerator(client=client, model=model)

    if output_dir is None:
        output_dir = Path("input") / model_to_dir(generator.model)

    output_dir.mkdir(parents=True, exist_ok=True)

    # Output file: reuse resume path or create new timestamped file
    if resume:
        output_file = resume
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        diff_tag = "_".join(d.value for d in target)
        output_file = output_dir / f"raw_{diff_tag}_{timestamp}.jsonl"

    # Open file for incremental append
    outfile = open(output_file, "a")

    def save_example(example):
        """Write each example to disk immediately."""
        outfile.write(json.dumps(example.model_dump(), cls=CustomEncoder) + "\n")
        outfile.flush()

    # Generate with progress
    remaining = total_target - len(existing_examples)
    console.print(f"\n[bold]Generating {remaining} examples (of {total_target} total)...[/bold]")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Generating...", total=total_target, completed=len(existing_examples))

        def callback(current, total, example):
            if example:
                diff = example.difficulty.value if hasattr(example.difficulty, 'value') else example.difficulty
                progress.update(task, completed=current, description=f"[{diff}] {example.persona_id}/{example.need_id}")

        new_examples = generator.generate_batch(
            target_distribution=target,
            n_per_need=n_per_need,
            language=language,
            progress_callback=callback,
            on_example_saved=save_example,
            existing_examples=existing_examples,
            persona_filter=[persona] if persona else None,
        )

    outfile.close()

    total_examples = len(existing_examples) + len(new_examples)
    console.print(f"\n[green]Generated {len(new_examples)} new examples → {output_file}[/green]")
    console.print(f"  Total in file: {total_examples}")

    # Summary by difficulty (all examples in file)
    by_diff = {}
    for ex in existing_examples + new_examples:
        diff_key = ex.difficulty.value if hasattr(ex.difficulty, 'value') else ex.difficulty
        by_diff[diff_key] = by_diff.get(diff_key, 0) + 1
    for d, count in sorted(by_diff.items()):
        console.print(f"  - {d}: {count}")

    # Auto-export to train/eval splits
    all_dicts = [ex.model_dump() for ex in existing_examples + new_examples]
    if all_dicts:
        n_train, n_eval = _write_splits(
            all_dicts,
            output_dir / "splits" / "train.jsonl",
            output_dir / "splits" / "eval.jsonl",
        )
        console.print(f"\n[bold green]Splits:[/bold green] {n_train} train + {n_eval} eval → {output_dir}/splits/")

    # Generate negatives
    if n_negatives > 0:
        negative_gen = NegativeGenerator(client=client)
        console.print(f"\n[bold]Generating {n_negatives} negative examples...[/bold]")
        negatives = negative_gen.generate_batch(n_negatives)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        neg_output = output_dir / f"negatives_{ts}.jsonl"
        with open(neg_output, "w") as f:
            for neg in negatives:
                example = negative_gen.to_generated_example(neg)
                f.write(json.dumps(example.model_dump()) + "\n")

        console.print(f"[green]Generated {len(negatives)} negatives → {neg_output}[/green]")


@app.command()
def validate(
    input: Path = typer.Option(
        Path("input/synthetic_raw.jsonl"),
        help="Input file path",
    ),
    output: Path = typer.Option(
        None,
        help="Output file path (default: <input-dir>/synthetic_validated.jsonl)",
    ),
    db_url: str = typer.Option(
        settings.db_url,
        help="PostgreSQL connection URL",
    ),
    layers: str = typer.Option(
        "auto,llm",
        help="Validation layers to run: auto,heuristics,llm (comma-separated)",
    ),
    min_score: float = typer.Option(4.0, help="Minimum quality score"),
):
    """Validate and score generated examples."""
    from anthropic import Anthropic
    from synth.validation import ValidationPipeline

    # Parse layers
    active_layers = [l.strip().lower() for l in layers.split(",")]
    use_llm = "llm" in active_layers
    use_heuristics = "heuristics" in active_layers

    if output is None:
        output = input.parent / "synthetic_validated.jsonl"

    console.print(f"[bold blue]Validation Pipeline[/bold blue]")
    console.print(f"Input: {input}")
    console.print(f"Layers: {', '.join(active_layers)}, Min score: {min_score}")

    # Load examples
    examples = []
    with open(input) as f:
        for line in f:
            examples.append(GeneratedExample(**json.loads(line)))

    console.print(f"Loaded {len(examples)} examples")

    # Initialize pipeline
    client = Anthropic() if use_llm else None
    pipeline = ValidationPipeline(
        db_url=db_url,
        client=client,
        llm_min_score=min_score,
        use_heuristics=use_heuristics,
    )

    # Validate with progress
    results = []
    stats = {"accepted": 0, "rejected": 0, "review": 0}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Validating...", total=len(examples))

        for example in examples:
            validation = pipeline.validate(example, skip_llm=not use_llm)
            results.append((example, validation))
            stats[validation.status] += 1
            progress.update(task, advance=1)

    # Save validated examples
    output.parent.mkdir(parents=True, exist_ok=True)
    accepted_count = 0

    with open(output, "w") as f:
        for example, validation in results:
            if validation.status == "accepted":
                validated = pipeline.to_validated_example(example, validation)
                f.write(json.dumps(validated.model_dump(), cls=CustomEncoder) + "\n")
                accepted_count += 1

    # Show statistics
    table = Table(title="Validation Results")
    table.add_column("Status", style="bold")
    table.add_column("Count")
    table.add_column("Percentage")

    total = len(examples)
    for status, count in stats.items():
        pct = f"{count/total*100:.1f}%"
        style = "green" if status == "accepted" else "red" if status == "rejected" else "yellow"
        table.add_row(status.capitalize(), str(count), pct, style=style)

    console.print(table)
    console.print(f"\n[green]Accepted: {accepted_count} → {output}[/green]")


@app.command()
def coverage(
    input: Path = typer.Option(
        Path("input/synthetic_validated.jsonl"),
        help="Input file path",
    ),
):
    """Show coverage report."""
    from synth.coverage import CoverageTracker
    from synth.personas import load_all_personas

    console.print(f"[bold blue]Coverage Report[/bold blue]")

    # Load examples
    tracker = CoverageTracker()
    with open(input) as f:
        for line in f:
            example = GeneratedExample(**json.loads(line))
            tracker.record(example)

    personas = load_all_personas()

    console.print(tracker.report(personas))


@app.command()
def export(
    input: Path = typer.Option(
        Path("input/synthetic_validated.jsonl"),
        help="Input file path",
    ),
    output_train: Path = typer.Option(
        None,
        help="Training output file (default: <input-dir>/splits/train.jsonl)",
    ),
    output_eval: Path = typer.Option(
        None,
        help="Evaluation output file (default: <input-dir>/splits/eval.jsonl)",
    ),
    eval_ratio: float = typer.Option(0.15, help="Evaluation set ratio"),
    include_negatives: bool = typer.Option(True, help="Include negative examples"),
    negatives_path: Path = typer.Option(
        Path("input/synthetic_negatives.jsonl"),
        help="Path to negative examples",
    ),
):
    """Export to ChatML training format."""
    import random

    if output_train is None:
        output_train = input.parent / "splits" / "train.jsonl"
    if output_eval is None:
        output_eval = input.parent / "splits" / "eval.jsonl"

    console.print(f"[bold blue]Export to Training Format[/bold blue]")

    examples = []
    with open(input) as f:
        for line in f:
            examples.append(json.loads(line))
    console.print(f"Loaded {len(examples)} examples")

    if include_negatives and negatives_path.exists():
        with open(negatives_path) as f:
            for line in f:
                examples.append(json.loads(line))
        console.print(f"Added negatives, total: {len(examples)}")

    n_train, n_eval = _write_splits(examples, output_train, output_eval, eval_ratio)
    console.print(f"[green]Train: {n_train} → {output_train}[/green]")
    console.print(f"[green]Eval: {n_eval} → {output_eval}[/green]")


@app.command()
def stats(
    input: Path = typer.Option(
        Path("input/synthetic_validated.jsonl"),
        help="Input file path",
    ),
):
    """Show dataset statistics."""
    from collections import Counter

    console.print(f"[bold blue]Dataset Statistics[/bold blue]")

    examples = []
    with open(input) as f:
        for line in f:
            examples.append(json.loads(line))

    # Counters
    by_difficulty = Counter(e.get("difficulty", "unknown") for e in examples)
    by_persona = Counter(e.get("persona_id", "unknown") for e in examples)
    by_need = Counter(e.get("need_id", "unknown") for e in examples)
    by_negative = Counter(e.get("is_negative", False) for e in examples)

    # Display
    table = Table(title=f"Dataset: {len(examples)} examples")
    table.add_column("Dimension")
    table.add_column("Value")
    table.add_column("Count")

    for diff, count in sorted(by_difficulty.items()):
        table.add_row("Difficulty", diff, str(count))

    table.add_row("", "", "")

    for persona, count in sorted(by_persona.items()):
        table.add_row("Persona", persona, str(count))

    table.add_row("", "", "")

    for need, count in sorted(by_need.items()):
        table.add_row("Need", need, str(count))

    table.add_row("", "", "")
    table.add_row("Negative", "True", str(by_negative.get(True, 0)))
    table.add_row("Negative", "False", str(by_negative.get(False, 0)))

    console.print(table)


@app.command()
def fix(
    input: Path = typer.Option(..., help="Input JSONL with generated examples"),
    output: Path = typer.Option(None, help="Output JSONL (default: input with _fixed suffix)"),
    db_url: str = typer.Option(settings.db_url, help="PostgreSQL connection URL"),
    dry_run: bool = typer.Option(False, help="Only report issues, don't regenerate"),
):
    """Fix generated examples by running static checks and regenerating bad SQL.

    Reads a raw/validated JSONL, identifies SQL with schema errors or DB failures,
    and regenerates them using the agentic loop with static checks.

    Examples:
        synth fix --input output/validated_20260401.jsonl
        synth fix --input output/validated_20260401.jsonl --dry-run
    """
    from anthropic import Anthropic
    from synth.generation import SyntheticGenerator
    from synth.generation.sql_checks import check_sql
    from synth.validation.executor import SQLExecutor
    logger = logging.getLogger("synth.cli.fix")

    if output is None:
        output = input.parent / f"{input.stem}_fixed.jsonl"

    # Load examples
    examples = []
    with open(input) as f:
        for line in f:
            if line.strip():
                examples.append(json.loads(line))

    console.print(f"[bold blue]Fix Pipeline[/bold blue]")
    console.print(f"Input: {input} ({len(examples)} examples)")
    console.print(f"DB: {db_url}")

    from synth.validation.executor import SQLExecutor
    executor = SQLExecutor(db_url)

    # Phase 1: Execute every SQL against DB to find real failures
    issues = []  # (index, example, error_msg)
    ok_count = 0

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Testing against DB...", total=len(examples))

        for i, ex in enumerate(examples):
            sql = ex.get("sql", "")
            if not sql:
                issues.append((i, ex, "No SQL"))
                progress.update(task, advance=1)
                continue

            result = executor.execute(sql)
            if result.success:
                ok_count += 1
            else:
                issues.append((i, ex, result.error or "Unknown error"))

            progress.update(task, advance=1)

    # Report
    console.print(f"\n[green]OK: {ok_count}[/green] | [red]Failing: {len(issues)}[/red]")

    if issues:
        from collections import Counter
        cats = Counter()
        for _, _, err in issues:
            err_lower = err.lower()
            if "column" in err_lower and "does not exist" in err_lower:
                cats["column_hallucination"] += 1
            elif "relation" in err_lower and "does not exist" in err_lower:
                cats["table_error"] += 1
            elif "syntax" in err_lower:
                cats["syntax_error"] += 1
            elif "function" in err_lower and "does not exist" in err_lower:
                cats["function_error"] += 1
            elif "type" in err_lower:
                cats["type_error"] += 1
            else:
                cats["other"] += 1

        issue_table = Table(title=f"Failures ({len(issues)})")
        issue_table.add_column("Type")
        issue_table.add_column("Count")
        for cat, count in cats.most_common():
            issue_table.add_row(cat, str(count))
        console.print(issue_table)

        console.print(f"\nSample failures:")
        for i, ex, err in issues[:5]:
            console.print(f"  [{i}] {ex.get('utterance', '')[:60]}")
            console.print(f"       {err[:120]}")

    if dry_run:
        console.print(f"\n[yellow]Dry run — no changes made[/yellow]")
        return

    if not issues:
        console.print(f"\n[green]All examples pass — file is clean[/green]")
        return

    # Phase 2: Regenerate failing SQL with agentic loop
    console.print(f"\n[bold]Regenerating {len(issues)} examples...[/bold]")

    from anthropic import Anthropic
    from synth.generation import SyntheticGenerator
    from synth.models import Difficulty, NeedDifficultyConfig

    client = Anthropic()
    generator = SyntheticGenerator(client=client, db_url=db_url)
    logger = logging.getLogger("synth.cli.fix")
    fixed_count = 0

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Fixing...", total=len(issues))

        for idx, ex, err_msg in issues:
            question = ex.get("utterance", "")
            difficulty_str = ex.get("difficulty", "easy")

            try:
                difficulty = Difficulty(difficulty_str)
            except ValueError:
                difficulty = Difficulty.EASY

            config = NeedDifficultyConfig(
                tables=["newshiftstats"],
                columns=[],
                question_examples=[],
            )

            combo_label = f"fix/{ex.get('persona_id', '?')}/{ex.get('need_id', '?')}"

            result = generator._generate_sql(
                question=question,
                config=config,
                difficulty=difficulty,
                combo_label=combo_label,
            )

            if result and result.sql:
                # Verify the fix actually executes
                verify = executor.execute(result.sql)
                if verify.success:
                    examples[idx]["sql"] = result.sql
                    examples[idx]["row_count"] = result.row_count
                    examples[idx]["fix_attempts"] = result.fix_attempts
                    fixed_count += 1
                else:
                    logger.warning("[%s] Regenerated but still fails: %s", combo_label, (verify.error or "")[:80])
            else:
                logger.warning("[%s] Failed to regenerate", combo_label)

            progress.update(task, advance=1)

    # Save
    with open(output, "w") as f:
        for ex in examples:
            f.write(json.dumps(ex, cls=CustomEncoder) + "\n")

    console.print(f"\n[green]Fixed {fixed_count}/{len(issues)} examples → {output}[/green]")
    console.print(f"  Total: {len(examples)} ({ok_count} ok + {fixed_count} fixed + {len(issues) - fixed_count} still broken)")


from synth.validation.evaluator import (
    extract_sql as _extract_sql,
    has_correct_format as _has_correct_format,
    run_evaluation,
)


@app.command()
def evaluate(
    input: Path = typer.Option(..., help="Input CSV/Excel with inference results"),
    output: Path = typer.Option(None, help="Output Excel with evaluation (default: input with _eval suffix)"),
    db_url: str = typer.Option(settings.db_url, help="PostgreSQL connection URL"),
):
    """Evaluate inference results against the database.

    Input CSV/Excel must have columns: question, raw_output.
    Extracts SQL from raw_output (supports <sql> tags and ```sql blocks),
    executes against DB, and produces a report.

    Examples:
        synth evaluate --input evaluations/Qwen3-0.6B_baseline_0shot_float16_20260402.xlsx
    """
    import pandas as pd

    # Create output folder: evaluations/{stem}_eval/
    stem = input.stem.replace("_eval", "")
    if output is None:
        eval_dir = input.parent / f"{stem}_eval"
    else:
        eval_dir = output.parent / output.stem

    eval_dir.mkdir(parents=True, exist_ok=True)
    output = eval_dir / f"{stem}_eval.xlsx"

    # Copy input file and eval dataset into eval folder
    import shutil
    input_copy = eval_dir / input.name
    if not input_copy.exists():
        shutil.copy2(input, input_copy)

    eval_jsonl = Path("input/splits/eval.jsonl")
    if eval_jsonl.exists():
        eval_copy = eval_dir / "eval.jsonl"
        if not eval_copy.exists():
            shutil.copy2(eval_jsonl, eval_copy)

    # Load input
    if input.suffix == ".csv":
        df = pd.read_csv(input)
    else:
        df = pd.read_excel(input, engine="openpyxl")

    required_cols = ["question", "raw_output"]
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        console.print(f"[red]Error: missing columns: {missing}[/red]")
        console.print(f"Required: question, raw_output (+ optional: expected_sql)")
        raise typer.Exit(1)

    console.print(f"[bold blue]Evaluation Pipeline[/bold blue]")
    console.print(f"Input: {input} ({len(df)} rows)")
    console.print(f"DB: {db_url}")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("Evaluating...", total=len(df))

        def _tick(i, total):
            progress.update(task, advance=1)

        df, metrics = run_evaluation(df, db_url, on_row=_tick)

    # Save
    df.to_excel(output, index=False, engine="openpyxl")
    console.print(f"\n[green]Results saved → {output}[/green]")

    # Pull metrics for the legacy report rendering below
    statuses = df["status"].tolist()
    errors = df["error"].tolist()
    correct_formats = df["correct_format"].tolist()
    n = metrics["total"]
    n_pass = metrics["n_pass"]
    n_empty = metrics["n_empty"]
    n_fail = metrics["n_fail"]
    n_no_sql = metrics["n_no_sql"]
    n_correct_fmt = metrics["n_correct_fmt"]
    exec_rate = metrics["exec_pct"]
    pass_rate = metrics["pass_pct"]

    table = Table(title="Evaluation Results")
    table.add_column("Metric", style="bold")
    table.add_column("Value")

    table.add_row("Total queries", str(n))
    table.add_row("Correct format (<sql>)", f"{n_correct_fmt}/{n} ({n_correct_fmt/n*100:.1f}%)")
    table.add_row("SQL executable", f"{n_pass + n_empty}/{n} ({exec_rate:.1f}%)")
    table.add_row("With results (PASS)", f"{n_pass}/{n} ({pass_rate:.1f}%)", style="green")
    table.add_row("Empty results", str(n_empty), style="yellow")
    table.add_row("SQL errors (FAIL)", str(n_fail), style="red")
    if n_no_sql > 0:
        table.add_row("No SQL extracted", str(n_no_sql), style="red")

    console.print(table)

    # Error breakdown
    if n_fail > 0:
        from collections import Counter
        error_types = Counter()
        for status, err in zip(statuses, errors):
            if status == "FAIL" and err:
                err_lower = err.lower()
                if "column" in err_lower and "does not exist" in err_lower:
                    error_types["column_hallucination"] += 1
                elif "syntax" in err_lower or "unrecognized token" in err_lower:
                    error_types["syntax_error"] += 1
                elif "relation" in err_lower or "no such table" in err_lower:
                    error_types["table_error"] += 1
                elif "division by zero" in err_lower:
                    error_types["division_by_zero"] += 1
                else:
                    error_types["other"] += 1

        err_table = Table(title="Error Breakdown")
        err_table.add_column("Type")
        err_table.add_column("Count")
        for err_type, count in error_types.most_common():
            err_table.add_row(err_type, str(count))
        console.print(err_table)

    # Breakdown by difficulty (if available)
    if "difficulty" in df.columns and df["difficulty"].notna().any():
        diff_table = Table(title="Results by Difficulty")
        diff_table.add_column("Difficulty", style="bold")
        diff_table.add_column("Total")
        diff_table.add_column("PASS")
        diff_table.add_column("EMPTY")
        diff_table.add_column("FAIL")
        diff_table.add_column("Exec %")
        diff_table.add_column("Pass %")
        diff_table.add_column("Format %")

        for diff in ["easy", "medium", "hard"]:
            mask = df["difficulty"] == diff
            if not mask.any():
                continue
            d_total = mask.sum()
            d_pass = ((df["status"] == "PASS") & mask).sum()
            d_empty = ((df["status"] == "EMPTY") & mask).sum()
            d_fail = ((df["status"] == "FAIL") & mask).sum()
            d_exec = (d_pass + d_empty) / d_total * 100
            d_pass_rate = d_pass / d_total * 100
            d_fmt = df.loc[mask, "correct_format"].sum() / d_total * 100

            style = "green" if d_pass_rate > 60 else "yellow" if d_pass_rate > 30 else "red"
            diff_table.add_row(
                diff, str(d_total), str(d_pass), str(d_empty), str(d_fail),
                f"{d_exec:.1f}%", f"{d_pass_rate:.1f}%", f"{d_fmt:.0f}%",
                style=style,
            )

        console.print(diff_table)

    # Breakdown by persona (if available)
    if "persona" in df.columns and df["persona"].notna().any():
        persona_table = Table(title="Results by Persona")
        persona_table.add_column("Persona", style="bold")
        persona_table.add_column("Total")
        persona_table.add_column("Pass %")
        persona_table.add_column("Exec %")

        for persona in sorted(df["persona"].dropna().unique()):
            mask = df["persona"] == persona
            p_total = mask.sum()
            p_pass = ((df["status"] == "PASS") & mask).sum()
            p_empty = ((df["status"] == "EMPTY") & mask).sum()
            p_exec = (p_pass + p_empty) / p_total * 100
            p_pass_rate = p_pass / p_total * 100

            style = "green" if p_pass_rate > 60 else "yellow" if p_pass_rate > 30 else "red"
            persona_table.add_row(
                persona, str(p_total), f"{p_pass_rate:.1f}%", f"{p_exec:.1f}%",
                style=style,
            )

        console.print(persona_table)

    # Save README alongside eval Excel
    readme_path = eval_dir / "README.md"
    model_name = df["model"].iloc[0] if "model" in df.columns else "unknown"
    few_shot_val = df["few_shot"].iloc[0] if "few_shot" in df.columns else "?"
    precision_val = df["precision"].iloc[0] if "precision" in df.columns else "?"

    lines = [
        f"# Evaluation: {output.stem}",
        "",
        f"- **Model**: {model_name}",
        f"- **Few-shot**: {few_shot_val}",
        f"- **Precision**: {precision_val}",
        f"- **Date**: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- **DB**: {db_url}",
        f"- **Eval samples**: {n}",
        "",
        "## Results",
        "",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Correct format (<sql>) | {n_correct_fmt}/{n} ({n_correct_fmt/n*100:.1f}%) |",
        f"| SQL executable | {n_pass + n_empty}/{n} ({exec_rate:.1f}%) |",
        f"| With results (PASS) | {n_pass}/{n} ({pass_rate:.1f}%) |",
        f"| Empty results | {n_empty} |",
        f"| SQL errors (FAIL) | {n_fail} |",
    ]
    if n_no_sql > 0:
        lines.append(f"| No SQL extracted | {n_no_sql} |")

    # Difficulty breakdown
    if "difficulty" in df.columns and df["difficulty"].notna().any():
        lines += ["", "## By Difficulty", "", "| Difficulty | Total | PASS | FAIL | Exec % | Pass % | Format % |", "|------------|-------|------|------|--------|--------|----------|"]
        for diff in ["easy", "medium", "hard"]:
            mask = df["difficulty"] == diff
            if not mask.any():
                continue
            d_total = mask.sum()
            d_pass = ((df["status"] == "PASS") & mask).sum()
            d_fail = ((df["status"] == "FAIL") & mask).sum()
            d_empty = ((df["status"] == "EMPTY") & mask).sum()
            d_exec = (d_pass + d_empty) / d_total * 100
            d_pass_rate = d_pass / d_total * 100
            d_fmt = df.loc[mask, "correct_format"].sum() / d_total * 100
            lines.append(f"| {diff} | {d_total} | {d_pass} | {d_fail} | {d_exec:.1f}% | {d_pass_rate:.1f}% | {d_fmt:.0f}% |")

    # Persona breakdown
    if "persona" in df.columns and df["persona"].notna().any():
        lines += ["", "## By Persona", "", "| Persona | Total | Pass % | Exec % |", "|---------|-------|--------|--------|"]
        for persona in sorted(df["persona"].dropna().unique()):
            mask = df["persona"] == persona
            p_total = mask.sum()
            p_pass = ((df["status"] == "PASS") & mask).sum()
            p_empty = ((df["status"] == "EMPTY") & mask).sum()
            p_exec = (p_pass + p_empty) / p_total * 100
            p_pass_rate = p_pass / p_total * 100
            lines.append(f"| {persona} | {p_total} | {p_pass_rate:.1f}% | {p_exec:.1f}% |")

    # Error breakdown
    if n_fail > 0:
        lines += ["", "## Errors", "", "| Type | Count |", "|------|-------|"]
        from collections import Counter as _Counter
        _err_types = _Counter()
        for status, err in zip(statuses, errors):
            if status == "FAIL" and err:
                err_lower = err.lower()
                if "column" in err_lower and "does not exist" in err_lower:
                    _err_types["column_hallucination"] += 1
                elif "syntax" in err_lower or "unrecognized token" in err_lower:
                    _err_types["syntax_error"] += 1
                elif "relation" in err_lower or "no such table" in err_lower:
                    _err_types["table_error"] += 1
                else:
                    _err_types["other"] += 1
        for etype, ecount in _err_types.most_common():
            lines.append(f"| {etype} | {ecount} |")

    readme_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    console.print(f"[green]README saved → {readme_path}[/green]")


@app.command()
def charts(
    eval_dir: Path = typer.Argument(
        ...,
        help="Evaluation directory (e.g. evaluations/v1 or evaluations/v2)",
    ),
    output_dir: Path = typer.Option(
        None,
        help="Output directory for charts (default: same as eval_dir)",
    ),
    baseline_dir: Path = typer.Option(
        None,
        help="Add baseline 0-shot evals from another directory to overview chart",
    ),
):
    """Generate comparison charts from all evaluations in a directory.

    Reads README.md files from *_eval/ subdirectories and produces:
    1. Overview bar chart (pass/exec/format rate)
    2. Difficulty breakdown (pass rate by easy/medium/hard)
    3. Persona heatmap (pass rate per persona x model)
    4. Error stacked bar (error types per run)
    5. Scaling line chart (pass rate vs model size, if applicable)

    Examples:
        synth charts evaluations/v1
        synth charts evaluations/v2
        synth charts evaluations/v2 --baseline-dir evaluations/v1
    """
    from synth.charts import generate_all

    console.print(f"[bold blue]Generating Charts[/bold blue]")
    console.print(f"Source: {eval_dir}")

    evals = generate_all(eval_dir, output_dir, baseline_dir)
    if evals:
        console.print(f"\n[green]Done: {len(evals)} evaluations, 5 charts → {output_dir or eval_dir}[/green]")


@app.command("eval-import")
def eval_import(
    source: Path = typer.Argument(..., help="Directory with *_eval/ subfolders (e.g. evaluations/v1)"),
    db_url: str = typer.Option(
        "postgresql://text2sql:text2sql@localhost:5433/evaluations",
        help="Evaluations DB connection URL",
    ),
    force: bool = typer.Option(False, help="Replace existing runs with the same name"),
):
    """Import existing evaluation xlsx files into the evaluations DB.

    Walks `source/*_eval/{stem}_eval.xlsx`, inserts each as an eval_runs row
    with source='import' + bulk inserts examples. Idempotent by run name.

    Examples:
        synth eval-import evaluations/v1
        synth eval-import evaluations/v2 --force
    """
    import re
    import pandas as pd
    import psycopg

    if not source.is_dir():
        console.print(f"[red]Not a directory: {source}[/red]")
        raise typer.Exit(1)

    eval_dirs = sorted(p for p in source.iterdir() if p.is_dir() and p.name.endswith("_eval"))
    if not eval_dirs:
        console.print(f"[yellow]No *_eval/ subfolders found in {source}[/yellow]")
        raise typer.Exit(0)

    console.print(f"[bold blue]Import {len(eval_dirs)} runs → {db_url}[/bold blue]")

    # Name pattern: Model_variant_Xshot_precision_YYYYMMDD
    name_re = re.compile(
        r"^(?P<model>.+?)_(?P<variant>baseline|finetuned|grpo|sft)_(?P<fs>\d+)shot_(?P<prec>\w+)_(?P<date>\d{8})$"
    )

    imported = 0
    skipped = 0
    with psycopg.connect(db_url) as conn:
        for edir in eval_dirs:
            stem = edir.name.removesuffix("_eval")
            xlsx = edir / f"{stem}_eval.xlsx"
            if not xlsx.exists():
                console.print(f"  [dim]skip (no xlsx): {edir.name}[/dim]")
                continue

            # Check existing
            existing = conn.execute(
                "SELECT id FROM eval_runs WHERE name = %s", (stem,)
            ).fetchone()
            if existing and not force:
                console.print(f"  [yellow]skip existing: {stem}[/yellow]")
                skipped += 1
                continue
            if existing and force:
                conn.execute("DELETE FROM eval_runs WHERE id = %s", (existing[0],))

            df = pd.read_excel(xlsx, engine="openpyxl")

            # Model metadata: prefer columns in the xlsx, fallback to name regex
            m = name_re.match(stem)
            model = _first_str(df, "model") or (f"{m.group('model')} ({m.group('variant')})" if m else None)
            few_shot = _first_int(df, "few_shot")
            if few_shot is None and m:
                few_shot = int(m.group("fs"))
            precision = _first_str(df, "precision") or (m.group("prec") if m else None)

            # Aggregate metrics from existing rows
            statuses = df["status"].tolist() if "status" in df.columns else []
            n = len(df)
            n_pass = statuses.count("PASS")
            n_empty = statuses.count("EMPTY")
            n_fail = statuses.count("FAIL")
            n_no_sql = statuses.count("NO_SQL")
            n_fmt = int(df["correct_format"].sum()) if "correct_format" in df.columns else None

            run_id = conn.execute(
                """
                INSERT INTO eval_runs (name, model, few_shot, precision, dataset_name,
                                       status, source, completed_at, total, n_pass,
                                       n_empty, n_fail, n_no_sql, n_correct_fmt)
                VALUES (%s, %s, %s, %s, %s, 'done', 'import', now(), %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (stem, model, few_shot, precision, xlsx.name,
                 n, n_pass, n_empty, n_fail, n_no_sql, n_fmt),
            ).fetchone()[0]

            # Bulk insert examples
            rows = []
            for i, row in df.iterrows():
                rows.append((
                    run_id,
                    int(row.get("idx", i) if not pd.isna(row.get("idx", i)) else i),
                    str(row.get("question", "")),
                    _nullable(row.get("raw_output")),
                    _nullable(row.get("generated_sql")),
                    bool(row["correct_format"]) if "correct_format" in df.columns and not pd.isna(row["correct_format"]) else None,
                    _nullable(row.get("status")),
                    _nullable(row.get("error")),
                    _nullable_int(row.get("row_count")),
                    _nullable_int(row.get("exec_time_ms")),
                    _nullable(row.get("difficulty")),
                    _nullable(row.get("persona")),
                    _nullable(row.get("expected_sql")),
                ))

            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO eval_examples
                      (run_id, idx, question, raw_output, generated_sql, correct_format,
                       status, error, row_count, exec_time_ms, difficulty, persona, expected_sql)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    rows,
                )
            conn.commit()
            console.print(f"  [green]✓[/green] {stem} ({n} rows)")
            imported += 1

    console.print(f"\n[bold green]Imported {imported}, skipped {skipped}[/bold green]")


def _first_str(df, col):
    if col not in df.columns:
        return None
    v = df[col].dropna()
    return str(v.iloc[0]) if len(v) else None


def _first_int(df, col):
    if col not in df.columns:
        return None
    v = df[col].dropna()
    if not len(v):
        return None
    try:
        return int(v.iloc[0])
    except (ValueError, TypeError):
        return None


def _nullable(v):
    import pandas as pd
    if v is None:
        return None
    if isinstance(v, float) and pd.isna(v):
        return None
    s = str(v)
    return s if s else None


def _nullable_int(v):
    import pandas as pd
    try:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return None
        return int(v)
    except (ValueError, TypeError):
        return None


@app.command("eval-migrate-legacy")
def eval_migrate_legacy(
    dataset_name: str = typer.Option("legacy_v1_v2", help="Dataset name to create"),
    description: str = typer.Option(
        "Auto-generated from existing v1/v2 runs before the dataset concept existed.",
        help="Dataset description",
    ),
    db_url: str = typer.Option(
        "postgresql://text2sql:text2sql@localhost:5433/evaluations",
        help="Evaluations DB connection URL",
    ),
    force: bool = typer.Option(False, help="Drop and recreate the dataset if it already exists"),
):
    """Create a dataset from legacy runs and link them.

    Collects unique (question, expected_sql, difficulty, persona, need) tuples
    from eval_examples of runs that have dataset_id IS NULL, creates a single
    dataset, and updates those runs' dataset_id.
    """
    import json
    import psycopg

    with psycopg.connect(db_url) as conn:
        existing = conn.execute(
            "SELECT id FROM datasets WHERE name = %s", (dataset_name,)
        ).fetchone()
        if existing and not force:
            console.print(f"[yellow]Dataset '{dataset_name}' already exists (id={existing[0]}). Use --force to recreate.[/yellow]")
            raise typer.Exit(0)
        if existing and force:
            conn.execute("DELETE FROM datasets WHERE id = %s", (existing[0],))

        # Gather examples from legacy runs: one representative per (question, expected_sql)
        conn.execute("""
            CREATE TEMP TABLE tmp_examples AS
            SELECT DISTINCT ON (e.question, COALESCE(e.expected_sql, ''))
                e.question, e.expected_sql, e.difficulty, e.persona
            FROM eval_examples e
            JOIN eval_runs r ON r.id = e.run_id
            WHERE r.dataset_id IS NULL
            ORDER BY e.question, COALESCE(e.expected_sql, ''), e.id
        """)
        n = conn.execute("SELECT count(*) FROM tmp_examples").fetchone()[0]
        if n == 0:
            console.print("[yellow]No legacy runs to migrate.[/yellow]")
            raise typer.Exit(0)

        ds_id = conn.execute(
            """
            INSERT INTO datasets (name, description, n_examples, checksum)
            VALUES (%s, %s, %s, NULL) RETURNING id
            """,
            (dataset_name, description, n),
        ).fetchone()[0]

        conn.execute("""
            INSERT INTO dataset_examples (dataset_id, idx, question, expected_sql, difficulty, persona, need, is_negative, raw)
            SELECT %s, row_number() OVER (ORDER BY question) - 1,
                   question, expected_sql, difficulty, persona, NULL, false, NULL
            FROM tmp_examples
        """, (ds_id,))

        updated = conn.execute(
            "UPDATE eval_runs SET dataset_id = %s WHERE dataset_id IS NULL",
            (ds_id,),
        ).rowcount
        conn.commit()

    console.print(f"[green]Created dataset '{dataset_name}' (id={ds_id}) with {n} examples; linked {updated} runs.[/green]")


if __name__ == "__main__":
    app()
