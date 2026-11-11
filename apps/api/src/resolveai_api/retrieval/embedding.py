import hashlib
import math
import re
from collections.abc import Sequence
from typing import Protocol

EMBEDDING_DIMENSIONS = 96
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
CANONICAL_TERMS = {
    "reimburse": "refund",
    "reimbursed": "refund",
    "reimbursement": "refund",
    "repayment": "refund",
    "purchase": "order",
    "checkout": "order",
    "recovery": "restore",
    "recover": "restore",
}


class EmbeddingProvider(Protocol):
    dimensions: int

    def embed(self, text: str) -> Sequence[float]: ...


class DeterministicHashEmbedding:
    """Credential-free, stable embedding used for local hybrid retrieval."""

    dimensions = EMBEDDING_DIMENSIONS

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        tokens = [CANONICAL_TERMS.get(item, item) for item in TOKEN_PATTERN.findall(text.lower())]
        features = [
            *tokens,
            *(f"{left}:{right}" for left, right in zip(tokens, tokens[1:], strict=False)),
        ]
        for feature in features:
            digest = hashlib.sha256(feature.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
        magnitude = math.sqrt(sum(value * value for value in vector))
        if magnitude:
            return [value / magnitude for value in vector]
        return vector
