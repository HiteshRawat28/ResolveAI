import hashlib
import re
from importlib import resources

from pydantic import BaseModel, ConfigDict

PROMPT_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*\.v[1-9][0-9]*$")


class PromptTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    identifier: str
    text: str
    sha256: str


class PromptRepository:
    def load(self, identifier: str) -> PromptTemplate:
        if not PROMPT_ID_PATTERN.fullmatch(identifier):
            raise ValueError("invalid prompt version identifier")
        resource = resources.files("resolveai_api").joinpath("llm", "prompts", f"{identifier}.md")
        text = resource.read_text(encoding="utf-8").strip()
        if not text:
            raise ValueError(f"prompt {identifier} is empty")
        return PromptTemplate(
            identifier=identifier,
            text=text,
            sha256=hashlib.sha256(text.encode()).hexdigest(),
        )
