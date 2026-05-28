"""Configuration and settings."""

from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings."""

    # Paths
    project_root: Path = Path(__file__).parent.parent
    schema_path: Path = project_root / "schema" / "schema_combined.txt"
    data_profile_path: Path = project_root / "schema" / "data_profile.json"
    output_dir: Path = project_root / "input"

    # Database
    db_url: str = "postgresql://text2sql:text2sql@localhost:5433/manufact"
    db_timeout_ms: int = 5000

    # Generation
    default_model: str = "claude-haiku-4-5-20251001"
    generation_temperature: float = 0.7
    max_retries: int = 2

    # Validation thresholds
    auto_threshold: float = 0.7
    heuristic_threshold: float = 0.6
    llm_min_score: float = 4.0

    # Auto-only mode thresholds
    auto_accept_threshold: float = 0.6  # Accept if auto_score >= this
    auto_review_threshold: float = 0.4  # Review if auto_score >= this, else reject

    # Target distribution
    target_easy: int = 155
    target_medium: int = 205
    target_hard: int = 140
    target_negatives: int = 50

    # Schema info (for validation)
    valid_tables: list[str] = ["newshiftstats", "recipestats", "reelchange", "reelstatistics"]
    date_range_start: str = "2025-05-17"
    date_range_end: str = "2026-05-17"

    class Config:
        env_prefix = "SYNTH_"


# Global settings instance
settings = Settings()


# Load schema once
def load_schema() -> str:
    """Load database schema from file."""
    if settings.schema_path.exists():
        return settings.schema_path.read_text(encoding="utf-8")
    return ""


# Valid columns per table (for validation)
# NOTE: Column names are case-sensitive and may require quoting in SQL
VALID_COLUMNS = {
    "newshiftstats": [
        "machine_id", "shift_start", "shift_end", "Recipe", "total_runtime",
        "runtime_below", "runtime_above", "total_downtime", "Average_Speed",
        "total_no_data", "REW_PerforationLenght", "REW_SheetsNumber",
        "Produced_Amount", "Rejected_Amount", "Performance[%]", "Quality [%]",
        "Availability[%]", "OEE[%]", "avg_Log_SheetsNumber_REW",
        "avg_Log_PerforationLenght_REW", "avg_Log_Diameter_REW", "avg_Core_Diameter_REW",
        "Date", "JobID", "MachineTypePosition", "UniqueID", "FactoryName",
        "CustomerName", "CustomerID", "WrappedPaper_perLog_meters",
        "Cluster_WrapperPaper_perLog", "avg_CuttingLenght_LSAW", "avg_Lenght_LSAW",
        "avg_LastTrimLenght_LSAW", "LSAW_format_combinations",
        "avg_RollDiameter_WRAP", "avg_RollLength_WRAP", "avg_RollIntoProduct_WRAP_BU",
        "WRAP_format_combinations", "avg_PackWidth_BU", "avg_PackDepth_BU",
        "avg_PackHeight_BU", "BUND_format_combinations", "FOLD_Sheet_Lenght",
        "FOLD_Sheet_Number", "avg_Sheet_Number_FOLD", "avg_Sheet_Lenght_FOLD",
        "avg_PaperWays_Number", "avg_Log_Height", "avg_LogLenght_F_LS_BN",
        "avg_CutNumber_F_LS_BN", "avg_CutLenght_F_LS_BN", "Downtime_Info", "Machine",
    ],
    "recipestats": [
        "machine_id", "shift_start", "shift_end", "Recipe", "total_runtime",
        "runtime_below", "runtime_above", "total_downtime", "Average_Speed",
        "total_no_data", "REW_PerforationLenght", "REW_SheetsNumber",
        "Produced_Amount", "Rejected_Amount", "Performance[%]", "Quality [%]",
        "Availability[%]", "OEE[%]", "avg_Log_SheetsNumber_REW",
        "avg_Log_PerforationLenght_REW", "avg_Log_Diameter_REW", "avg_Core_Diameter_REW",
        "Date", "JobID", "MachineTypePosition", "UniqueID", "FactoryName",
        "CustomerName", "CustomerID", "WrappedPaper_perLog_meters",
        "Cluster_WrapperPaper_perLog", "avg_Log_CuttingLenght_LSAW",
        "avg_Log_Lenght_LSAW", "avg_Log_LastTrimLenght_LSAW",
        "avg_RollDiameter_WRAP", "avg_RollLength_WRAP",
        "avg_NumberRollWrapperDepth_WRAP", "avg_NumberRollWrapperWidth_WRAP",
        "avg_NumberRollWrapperHeight_WRAP", "WRAP_format_combinations",
        "avg_PackWidth_BUND", "avg_PackDepth_BUND", "avg_PackHeight_BUND",
        "avg_RollIntoProduct_BUND", "BUND_format_combinations",
        "FOLD_Sheet_Lenght", "FOLD_Sheet_Number", "avg_Log_Height_FOLD",
        "avg_Sheet_Lenght_FOLD", "avg_Sheet_Number_FOLD", "avg_LogLenght_F_LS",
        "avg_CutNumber_F_LS", "avg_CutLenght_F_LS_BN", "avg_SheetLenght_F_LS_BN",
        "Downtime_Info", "Machine",
    ],
    "reelchange": [
        "machine_id", "shift_start", "shift_end", "Date", "start_reel_change",
        "UNW_selected", "Starting_previous_reel", "End_previous_reel_(mm)",
        "Start_new_reel_(mm)", "End_previous_reel_[%]", "Start_new_reel_[%]",
        "Recipe_before_reelChange", "Recipe_after_reelChange",
        "Reel_Downtime_duration_min", "downtime_duration_min", "Duration cluster",
        "Line_productivity_status", "MachineTypePosition", "JobID", "UniqueID",
        "FactoryName", "CustomerName", "CustomerID",
    ],
    "reelstatistics": [
        "machine_id", "shift_start", "shift_end", "Date", "Unwinding_start",
        "UNW_selected", "Start_reel_(mm)", "End_reel_(mm)", "Logs_produced",
        "Unwound_paper", "ReelDuration_min", "Product combination",
        "MachineTypePosition", "JobID", "UniqueID", "FactoryName",
        "CustomerName", "CustomerID",
    ],
}

# Columns requiring double-quotes in SQL (contain special chars, spaces, or are mixed-case)
# Lowercase-only columns without special chars (machine_id, shift_start, total_runtime, etc.) do NOT need quotes
QUOTED_COLUMNS = [
    "Recipe", "Average_Speed", "REW_PerforationLenght", "REW_SheetsNumber",
    "Produced_Amount", "Rejected_Amount", "Performance[%]", "Quality [%]",
    "Availability[%]", "OEE[%]", "avg_Log_SheetsNumber_REW",
    "avg_Log_PerforationLenght_REW", "avg_Log_Diameter_REW", "avg_Core_Diameter_REW",
    "Date", "JobID", "MachineTypePosition", "UniqueID", "FactoryName",
    "CustomerName", "CustomerID", "Downtime_Info", "Machine",
    "UNW_selected", "Duration cluster", "Product combination",
    # and many more — any column starting with uppercase or containing special chars
]
