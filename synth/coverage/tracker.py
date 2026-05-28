"""Track coverage of generated examples."""

from collections import defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path

from synth.models import Difficulty, GeneratedExample, Persona, Need


@dataclass
class CoverageCell:
    """Coverage for a single combination."""
    persona_id: str
    need_id: str
    difficulty: Difficulty
    count: int = 0
    target: int = 0


class CoverageTracker:
    """Track coverage of persona × need × difficulty combinations."""

    def __init__(self):
        # coverage[difficulty][persona_id][need_id] = count
        self.coverage: dict[Difficulty, dict[str, dict[str, int]]] = defaultdict(
            lambda: defaultdict(lambda: defaultdict(int))
        )
        self.total = 0
        self.by_difficulty: dict[Difficulty, int] = defaultdict(int)
        self.by_persona: dict[str, int] = defaultdict(int)
        self.by_need: dict[str, int] = defaultdict(int)

    def record(self, example: GeneratedExample):
        """Record a generated example."""
        self.coverage[example.difficulty][example.persona_id][example.need_id] += 1
        self.total += 1
        self.by_difficulty[example.difficulty] += 1
        self.by_persona[example.persona_id] += 1
        self.by_need[example.need_id] += 1

    def get_count(
        self,
        difficulty: Difficulty,
        persona_id: str,
        need_id: str,
    ) -> int:
        """Get count for a specific combination."""
        return self.coverage[difficulty][persona_id][need_id]

    def get_underrepresented(
        self,
        difficulty: Difficulty,
        personas: dict[str, Persona],
    ) -> tuple[Persona, Need] | None:
        """Get the most underrepresented combination for a difficulty."""
        min_count = float("inf")
        best = None

        for p_id, persona in personas.items():
            for need in persona.needs:
                # Skip if difficulty doesn't exist for this need
                if difficulty not in need.get_difficulties():
                    continue

                count = self.get_count(difficulty, p_id, need.id)
                if count < min_count:
                    min_count = count
                    best = (persona, need)

        return best

    def get_coverage_matrix(
        self,
        difficulty: Difficulty,
        personas: dict[str, Persona],
    ) -> dict[str, dict[str, int]]:
        """Get coverage matrix for a difficulty level."""
        matrix = {}
        # Collect all need ids
        all_need_ids = set()
        for persona in personas.values():
            for need in persona.needs:
                all_need_ids.add(need.id)

        for p_id in personas:
            matrix[p_id] = {}
            for need_id in all_need_ids:
                matrix[p_id][need_id] = self.get_count(difficulty, p_id, need_id)
        return matrix

    def get_statistics(self) -> dict:
        """Get coverage statistics."""
        return {
            "total": self.total,
            "by_difficulty": dict(self.by_difficulty),
            "by_persona": dict(self.by_persona),
            "by_need": dict(self.by_need),
        }

    def report(self, personas: dict[str, Persona] = None, intents: dict = None) -> str:
        """Generate a coverage report."""
        lines = [
            "=" * 60,
            "COVERAGE REPORT",
            "=" * 60,
            f"\nTotal examples: {self.total}",
            "\n## By Difficulty",
        ]

        for diff in Difficulty:
            lines.append(f"  {diff.value}: {self.by_difficulty.get(diff, 0)}")

        lines.append("\n## By Persona")
        for persona_id, count in sorted(self.by_persona.items()):
            lines.append(f"  {persona_id}: {count}")

        lines.append("\n## By Need")
        for need_id, count in sorted(self.by_need.items()):
            lines.append(f"  {need_id}: {count}")

        if personas:
            lines.append("\n## Coverage Matrix (by difficulty)")

            # Collect all need ids
            all_need_ids = sorted(set(
                need.id
                for persona in personas.values()
                for need in persona.needs
            ))

            for diff in Difficulty:
                lines.append(f"\n### {diff.value.upper()}")
                matrix = self.get_coverage_matrix(diff, personas)

                # Header
                header = "persona".ljust(25) + " | " + " | ".join(n[:12].ljust(12) for n in all_need_ids)
                lines.append(header)
                lines.append("-" * len(header))

                # Rows
                for p_id in personas:
                    row = p_id.ljust(25) + " | "
                    row += " | ".join(str(matrix[p_id].get(n_id, 0)).ljust(12) for n_id in all_need_ids)
                    lines.append(row)

        lines.append("\n" + "=" * 60)
        return "\n".join(lines)

    def save(self, path: Path):
        """Save coverage data to file."""
        data = {
            "total": self.total,
            "by_difficulty": {d.value: c for d, c in self.by_difficulty.items()},
            "by_persona": dict(self.by_persona),
            "by_need": dict(self.by_need),
            "matrix": {
                diff.value: {
                    p_id: dict(needs)
                    for p_id, needs in personas.items()
                }
                for diff, personas in self.coverage.items()
            },
        }
        path.write_text(json.dumps(data, indent=2))

    @classmethod
    def load(cls, path: Path) -> "CoverageTracker":
        """Load coverage data from file."""
        tracker = cls()
        if not path.exists():
            return tracker

        data = json.loads(path.read_text())
        tracker.total = data.get("total", 0)

        for diff_str, count in data.get("by_difficulty", {}).items():
            tracker.by_difficulty[Difficulty(diff_str)] = count

        tracker.by_persona = defaultdict(int, data.get("by_persona", {}))
        tracker.by_need = defaultdict(int, data.get("by_need", {}))

        for diff_str, personas in data.get("matrix", {}).items():
            diff = Difficulty(diff_str)
            for p_id, needs in personas.items():
                for n_id, count in needs.items():
                    tracker.coverage[diff][p_id][n_id] = count

        return tracker
