import re
from pathlib import Path

import yaml

from .errors import RecordNotFound
from .scenario_schemas import ScenarioDefinition, ScenarioSummary


class ScenarioCatalog:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    @classmethod
    def default(cls) -> "ScenarioCatalog":
        return cls(Path(__file__).resolve().parent.parent / "scenarios")

    def list(self) -> list[ScenarioSummary]:
        definitions = [self._load_path(path) for path in sorted(self.directory.glob("*.yaml"))]
        latest: dict[str, ScenarioDefinition] = {}
        for definition in definitions:
            current = latest.get(definition.id)
            if current is None or definition.version > current.version:
                latest[definition.id] = definition
        return [
            ScenarioSummary(
                id=item.id,
                version=item.version,
                family=item.family,
                difficulty=item.difficulty,
                title=item.title,
            )
            for item in sorted(latest.values(), key=lambda definition: definition.id)
        ]

    def load(self, scenario_id: str) -> ScenarioDefinition:
        if re.fullmatch(r"[a-z][a-z0-9_]+", scenario_id) is None:
            raise RecordNotFound("scenario definition not found")
        matches = [
            self._load_path(path) for path in sorted(self.directory.glob(f"{scenario_id}.v*.yaml"))
        ]
        if not matches:
            raise RecordNotFound("scenario definition not found")
        return max(matches, key=lambda item: item.version)

    @staticmethod
    def _load_path(path: Path) -> ScenarioDefinition:
        with path.open(encoding="utf-8") as stream:
            payload = yaml.safe_load(stream)
        return ScenarioDefinition.model_validate(payload)
