"""Synthetic Text-to-SQL data generation library."""

from synth.models import (
    Difficulty,
    Persona,
    Need,
    NeedDifficultyConfig,
    GeneratedExample,
    ValidatedExample,
    ValidationResult,
    ErrorCategory,
)

__version__ = "0.2.0"
__all__ = [
    "Difficulty",
    "Persona",
    "Need",
    "NeedDifficultyConfig",
    "GeneratedExample",
    "ValidatedExample",
    "ValidationResult",
    "ErrorCategory",
]
