"""Load personas from YAML files."""

from pathlib import Path
import yaml
from synth.models import Persona

PERSONAS_DIR = Path(__file__).parent


def load_persona(persona_id: str) -> Persona:
    """Load a single persona by ID."""
    path = PERSONAS_DIR / f"{persona_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Persona not found: {persona_id}")
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return Persona(**data)


def load_all_personas() -> dict[str, Persona]:
    """Load all personas from YAML files."""
    personas = {}
    for path in PERSONAS_DIR.glob("*.yaml"):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        persona = Persona(**data)
        personas[persona.id] = persona
    return personas


def list_persona_ids() -> list[str]:
    """List all available persona IDs."""
    return [p.stem for p in PERSONAS_DIR.glob("*.yaml")]
