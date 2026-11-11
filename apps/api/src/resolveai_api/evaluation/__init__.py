"""Reproducible, contract-driven evaluation for ResolveAI systems."""

from .runner import EvaluationRunner
from .schemas import BenchmarkReport, SystemVariant

__all__ = ["BenchmarkReport", "EvaluationRunner", "SystemVariant"]
