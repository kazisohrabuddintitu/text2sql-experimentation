"""Layer 2: Heuristic validation checks."""

import re
from synth.models import (
    Difficulty,
    HeuristicValidation,
    GeneratedExample,
    AutoValidation,
    Intent,
)


class HeuristicValidator:
    """Layer 2: Heuristic-based validation."""

    def validate(
        self,
        example: GeneratedExample,
        auto_result: AutoValidation,
        intent: Intent | None = None,
    ) -> HeuristicValidation:
        """Run all heuristic validation checks."""
        result = HeuristicValidation()

        result.complexity_match = self._check_complexity_match(
            example.sql, example.difficulty
        )
        result.intent_alignment = self._check_intent_alignment(
            example.sql, example.utterance, intent
        )
        result.result_plausibility = self._check_result_plausibility(
            example.sql, auto_result
        )
        result.completeness = self._check_completeness(
            example.sql, example.utterance
        )

        return result

    def _check_complexity_match(self, sql: str, difficulty: Difficulty) -> float:
        """Verify SQL complexity matches declared difficulty."""
        sql_upper = sql.upper()

        # Count complexity indicators
        complexity_indicators = {
            "JOIN": sql_upper.count("JOIN"),
            "SUBQUERY": sql.count("SELECT") - 1,  # Additional SELECTs
            "WINDOW": 1 if "OVER(" in sql_upper or "OVER (" in sql_upper else 0,
            "CTE": 1 if sql_upper.strip().startswith("WITH") else 0,
            "CASE": sql_upper.count("CASE"),
            "UNION": sql_upper.count("UNION"),
            "GROUP_BY": 1 if "GROUP BY" in sql_upper else 0,
            "HAVING": 1 if "HAVING" in sql_upper else 0,
            "SUBQUERY_WHERE": 1 if re.search(r"WHERE.*\(SELECT", sql_upper) else 0,
        }

        complexity_score = (
            complexity_indicators["JOIN"] * 2 +
            complexity_indicators["SUBQUERY"] * 2 +
            complexity_indicators["WINDOW"] * 3 +
            complexity_indicators["CTE"] * 2 +
            complexity_indicators["CASE"] * 1 +
            complexity_indicators["UNION"] * 2 +
            complexity_indicators["GROUP_BY"] * 1 +
            complexity_indicators["HAVING"] * 1 +
            complexity_indicators["SUBQUERY_WHERE"] * 2
        )

        expected_complexity = {
            Difficulty.EASY: (0, 1),
            Difficulty.MEDIUM: (1, 4),
            Difficulty.HARD: (3, 20),
        }

        min_expected, max_expected = expected_complexity[difficulty]

        if min_expected <= complexity_score <= max_expected:
            return 1.0
        elif complexity_score < min_expected:
            # Under-complex for difficulty
            return 0.5
        else:
            # Over-complex (might be OK for easier queries)
            return 0.7

    def _check_intent_alignment(
        self,
        sql: str,
        utterance: str,
        intent: Intent | None,
    ) -> float:
        """Check if SQL aligns with the stated intent."""
        sql_upper = sql.upper()
        utterance_lower = utterance.lower()

        # Basic intent detection from utterance
        detected_intent_features = {
            "comparison": any(w in utterance_lower for w in [
                "compare", "vs", "versus", "difference", "better", "worse"
            ]),
            "trend": any(w in utterance_lower for w in [
                "trend", "over time", "evolution", "history", "daily", "weekly"
            ]),
            "anomaly": any(w in utterance_lower for w in [
                "below", "above", "threshold", "outlier", "unusual", "problem"
            ]),
            "top_n": any(w in utterance_lower for w in [
                "top", "best", "worst", "highest", "lowest", "most", "least"
            ]),
            "aggregation": any(w in utterance_lower for w in [
                "average", "total", "sum", "count", "mean"
            ]),
            "grouping": any(w in utterance_lower for w in [
                "by machine", "per machine", "by day", "by shift", "each"
            ]),
        }

        # Check SQL features
        sql_features = {
            "comparison": "UNION" in sql_upper or sql.count("SELECT") > 1,
            "trend": "ORDER BY" in sql_upper and ("DATE" in sql_upper or "shift_start" in sql.lower()),
            "anomaly": "<" in sql or ">" in sql or "HAVING" in sql_upper,
            "top_n": "LIMIT" in sql_upper and "ORDER BY" in sql_upper,
            "aggregation": any(agg in sql_upper for agg in ["AVG", "SUM", "COUNT", "MIN", "MAX"]),
            "grouping": "GROUP BY" in sql_upper,
        }

        # Calculate alignment score
        matches = 0
        checks = 0

        for feature, expected in detected_intent_features.items():
            if expected:
                checks += 1
                if sql_features.get(feature, False):
                    matches += 1

        if checks == 0:
            return 1.0  # No specific intent detected, assume OK

        return matches / checks

    def _check_result_plausibility(
        self,
        sql: str,
        auto_result: AutoValidation,
    ) -> float:
        """Check if results are plausible."""
        if not auto_result.execution_ok:
            return 0.0

        if auto_result.row_count is None:
            return 0.5

        # Empty result might be OK or might be wrong filter
        if auto_result.row_count == 0:
            # Check if query has very specific filters that might legitimately return 0
            sql_upper = sql.upper()
            has_specific_filter = (
                "WHERE" in sql_upper and
                ("=" in sql or "LIKE" in sql_upper or "BETWEEN" in sql_upper)
            )
            return 0.5 if has_specific_filter else 0.3

        # Check sample results for plausibility
        if auto_result.sample_results and auto_result.columns_returned:
            score = 1.0

            for col_idx, col_name in enumerate(auto_result.columns_returned):
                col_lower = col_name.lower()

                # Check OEE values (should be 0-100)
                if "oee" in col_lower:
                    for row in auto_result.sample_results:
                        try:
                            val = float(row[col_idx]) if row[col_idx] else 0
                            if val < 0 or val > 100:
                                score -= 0.2
                        except (ValueError, TypeError):
                            pass

                # Check counts (should be positive)
                if "count" in col_lower or "occurrences" in col_lower:
                    for row in auto_result.sample_results:
                        try:
                            val = int(row[col_idx]) if row[col_idx] else 0
                            if val < 0:
                                score -= 0.2
                        except (ValueError, TypeError):
                            pass

            return max(0.0, score)

        return 1.0

    def _check_completeness(self, sql: str, utterance: str) -> float:
        """Check if SQL fully addresses the question."""
        utterance_lower = utterance.lower()
        sql_upper = sql.upper()

        score = 1.0

        # Check for expected components based on utterance
        checks = [
            # If asking for specific machine, should have machine_id filter or group
            (
                any(w in utterance_lower for w in ["machine 33", "machine_id"]),
                "machine_id" in sql.lower() or "33" in sql
            ),
            # If asking about time period, should have date filter
            (
                any(w in utterance_lower for w in ["this month", "this week", "october", "september", "today"]),
                "shift_start" in sql.lower() or "date" in sql.lower()
            ),
            # If asking about machine type, should filter or group by type
            (
                any(w in utterance_lower for w in ["rew", "rewinder", "log saw", "ls machine"]),
                "machinetype" in sql.lower()
            ),
            # If asking "top N", should have ORDER BY and LIMIT
            (
                any(w in utterance_lower for w in ["top 5", "top 3", "top 10", "best 5"]),
                "ORDER BY" in sql_upper and "LIMIT" in sql_upper
            ),
            # If asking "per machine" or "by machine", should GROUP BY
            (
                any(w in utterance_lower for w in ["per machine", "by machine", "each machine"]),
                "GROUP BY" in sql_upper and "machine_id" in sql.lower()
            ),
        ]

        for should_have, has_it in checks:
            if should_have and not has_it:
                score -= 0.2

        return max(0.0, score)
