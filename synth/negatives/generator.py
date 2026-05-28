"""Generate negative examples (impossible queries)."""

import random
import uuid
from datetime import datetime, timezone
from typing import Literal

from anthropic import Anthropic

from synth.models import NegativeExample, GeneratedExample
from synth.personas import load_all_personas
from synth.config import settings


# Templates for negative examples
NEGATIVE_TEMPLATES = {
    "missing_data": [
        {
            "question": "What is the energy consumption per machine this month?",
            "response": "I cannot answer this question. The database contains production metrics (OEE, production amounts, downtime) but does not include energy consumption data.",
            "reason": "Energy consumption data is not available in the schema",
        },
        {
            "question": "Who was the operator during the night shift?",
            "response": "I cannot answer this question. The database contains machine-level metrics but does not include operator or personnel information.",
            "reason": "Operator/personnel data is not available",
        },
        {
            "question": "What is the cost per unit produced?",
            "response": "I cannot answer this question. The database contains production quantities but does not include cost or pricing information.",
            "reason": "Cost/financial data is not available",
        },
        {
            "question": "What was the temperature in the production hall?",
            "response": "I cannot answer this question. The database contains machine metrics but does not include environmental data like temperature or humidity.",
            "reason": "Environmental sensor data is not available",
        },
        {
            "question": "Show me the maintenance schedule for next week",
            "response": "I cannot answer this question. The database contains historical downtime data but does not include maintenance schedules or planned interventions.",
            "reason": "Maintenance planning data is not available",
        },
        {
            "question": "What raw materials were used in production?",
            "response": "I cannot answer this question. The database contains production output metrics but does not include raw material or inventory information.",
            "reason": "Material/inventory data is not available",
        },
    ],
    "capability": [
        {
            "question": "Predict the OEE for tomorrow",
            "response": "I cannot make predictions. I can only analyze historical data. Would you like to see recent OEE trends instead?",
            "reason": "Predictions are not possible with SQL queries",
        },
        {
            "question": "What should we do to improve production?",
            "response": "I cannot provide recommendations. I can show you data analysis (lowest OEE machines, highest downtime, etc.) that might help inform decisions.",
            "reason": "Recommendations require domain expertise beyond SQL",
        },
        {
            "question": "Send an alert when OEE drops below 70%",
            "response": "I cannot set up alerts or monitoring. I can only query historical data. You would need a separate monitoring system for real-time alerts.",
            "reason": "Real-time monitoring is not a SQL capability",
        },
        {
            "question": "Why did machine 33124 stop yesterday?",
            "response": "I can show you that machine 33124 had downtime events yesterday, but I cannot determine the specific cause. The database records downtime duration but not detailed root cause information.",
            "reason": "Root cause analysis requires more detailed data",
        },
    ],
    "granularity": [
        {
            "question": "Show me minute-by-minute production data",
            "response": "The data is aggregated at shift level (8-hour periods), not minute-by-minute. I can show you shift-level production data instead.",
            "reason": "Data granularity is per-shift, not per-minute",
        },
        {
            "question": "What was the production at 3:45 PM exactly?",
            "response": "The data is recorded at shift level (8-hour aggregates), not at specific timestamps. I can show you the afternoon shift (14:00-22:00) production instead.",
            "reason": "Point-in-time queries not possible with shift-level data",
        },
        {
            "question": "Show me real-time machine status",
            "response": "The database contains historical shift data, not real-time status. The most recent data available is from the last completed shift.",
            "reason": "Real-time data is not available",
        },
    ],
    "time_range": [
        {
            "question": "What was the production in January 2024?",
            "response": "The data available covers August 2025 to October 2025. I cannot query data from January 2024 as it is not in the database.",
            "reason": "Requested date is outside available range",
        },
        {
            "question": "Show me last year's OEE trends",
            "response": "The database only contains data from August 2025 to October 2025. Historical data from 2024 is not available.",
            "reason": "Historical data before August 2025 not available",
        },
        {
            "question": "Compare production with December 2025",
            "response": "The data available only covers up to October 2025. December 2025 data is not yet available in the database.",
            "reason": "Future date requested",
        },
    ],
}


LLM_NEGATIVE_PROMPT = """Generate plausible but impossible questions for a manufacturing database.

The database contains:
- Production metrics (OEE, produced amounts, downtime, speed)
- Shift-level data (8-hour aggregates)
- Machine-level information (machine_id, type REW/LS)
- Date range: August 2025 - October 2025

What the database does NOT contain:
- Energy/utility consumption
- Operator/personnel info
- Costs/pricing
- Environmental data (temperature, humidity)
- Maintenance schedules
- Raw materials/inventory
- Real-time data (only historical shifts)
- Minute-level granularity

Generate {n} questions that a {persona_name} might realistically ask but that CANNOT be answered with this database.

For each question, provide:
1. The question
2. A polite response explaining why it cannot be answered
3. The category: missing_data, capability, granularity, or time_range

Respond in JSON format:
[
  {{"question": "...", "response": "...", "category": "...", "reason": "..."}}
]
"""


class NegativeGenerator:
    """Generate negative examples (impossible queries)."""

    def __init__(self, client: Anthropic | None = None):
        self.client = client or Anthropic()
        self.personas = load_all_personas()

    def from_templates(self, n: int | None = None) -> list[NegativeExample]:
        """Generate negative examples from predefined templates."""
        all_templates = []
        for category, templates in NEGATIVE_TEMPLATES.items():
            for t in templates:
                all_templates.append({**t, "category": category})

        if n is not None:
            all_templates = random.sample(all_templates, min(n, len(all_templates)))

        examples = []
        for t in all_templates:
            examples.append(NegativeExample(
                id=self._generate_id(),
                utterance=t["question"],
                expected_response=t["response"],
                category=t["category"],
                reason=t["reason"],
            ))

        return examples

    def from_llm(
        self,
        n: int = 10,
        persona_id: str | None = None,
    ) -> list[NegativeExample]:
        """Generate negative examples using LLM."""
        persona = self.personas.get(persona_id) if persona_id else random.choice(list(self.personas.values()))

        prompt = LLM_NEGATIVE_PROMPT.format(
            n=n,
            persona_name=persona.name,
        )

        response = self.client.messages.create(
            model=settings.default_model,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
        )

        import json
        try:
            text = response.content[0].text.strip()
            # Handle markdown wrapping
            if text.startswith("```"):
                lines = text.split("\n")
                text = "\n".join(l for l in lines if not l.strip().startswith("```"))

            data = json.loads(text)

            examples = []
            for item in data:
                examples.append(NegativeExample(
                    id=self._generate_id(),
                    utterance=item["question"],
                    expected_response=item["response"],
                    category=item.get("category", "missing_data"),
                    reason=item.get("reason", ""),
                    persona_id=persona.id,
                ))

            return examples

        except (json.JSONDecodeError, KeyError):
            return []

    def from_perturbation(
        self,
        valid_examples: list[GeneratedExample],
        n: int = 10,
    ) -> list[NegativeExample]:
        """Generate negatives by perturbing valid examples."""
        perturbations = [
            # Replace metric with non-existent one
            (r"\boee_total\b", "energy_consumption", "missing_data", "Energy data not available"),
            (r"\bproduced_amount\b", "operator_hours", "missing_data", "Operator data not available"),
            (r"\btotal_downtime\b", "maintenance_cost", "missing_data", "Cost data not available"),
            # Change time references
            (r"2025-10", "2024-01", "time_range", "Data only available from Aug-Oct 2025"),
            (r"2025-09", "2023-06", "time_range", "Data only available from Aug-Oct 2025"),
            # Add impossible requests
            (r"SELECT", "PREDICT", "capability", "Predictions not possible with SQL"),
        ]

        examples = []
        sampled = random.sample(valid_examples, min(n * 2, len(valid_examples)))

        for example in sampled:
            if len(examples) >= n:
                break

            # Try to perturb the utterance
            for pattern, replacement, category, reason in perturbations:
                import re
                if re.search(pattern, example.sql, re.IGNORECASE):
                    # Create perturbed question
                    perturbed_q = example.utterance

                    # Simple perturbation based on category
                    if category == "missing_data":
                        perturbed_q = perturbed_q.replace("OEE", "energy consumption")
                        perturbed_q = perturbed_q.replace("production", "maintenance cost")
                    elif category == "time_range":
                        perturbed_q = perturbed_q.replace("this month", "last year")
                        perturbed_q = perturbed_q.replace("October", "January 2024")

                    if perturbed_q != example.utterance:
                        examples.append(NegativeExample(
                            id=self._generate_id(),
                            utterance=perturbed_q,
                            expected_response=f"I cannot answer this question. {reason}.",
                            category=category,
                            reason=reason,
                        ))
                        break

        return examples

    def generate_batch(
        self,
        n: int = 50,
        mix: dict[str, float] | None = None,
    ) -> list[NegativeExample]:
        """Generate batch of negative examples with mixed strategies."""
        if mix is None:
            mix = {"templates": 0.6, "llm": 0.4}

        examples = []

        # From templates
        n_templates = int(n * mix.get("templates", 0.5))
        examples.extend(self.from_templates(n_templates))

        # From LLM
        n_llm = int(n * mix.get("llm", 0.5))
        if n_llm > 0:
            examples.extend(self.from_llm(n_llm))

        return examples[:n]

    def to_generated_example(self, negative: NegativeExample) -> GeneratedExample:
        """Convert NegativeExample to GeneratedExample format."""
        return GeneratedExample(
            id=negative.id,
            utterance=negative.utterance,
            sql=negative.expected_response,  # Response instead of SQL
            persona_id=negative.persona_id or "unknown",
            need_id="negative",
            difficulty="easy",
            is_negative=True,
            negative_category=negative.category,
        )

    def _generate_id(self) -> str:
        """Generate unique ID."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        unique = uuid.uuid4().hex[:6]
        return f"neg_{timestamp}_{unique}"
