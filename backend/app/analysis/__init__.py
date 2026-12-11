"""Analysis pipeline: context, role prompts, gate and thesis persistence."""

from app.analysis.context import ContextError, build_context
from app.analysis.gate import evaluate_thesis
from app.analysis.pipeline import (
    AnalysisError,
    ThesisResult,
    parse_json_response,
    run_analysis,
)
from app.analysis.prompts import ROLE_PROMPTS

__all__ = [
    "ROLE_PROMPTS",
    "AnalysisError",
    "ContextError",
    "ThesisResult",
    "build_context",
    "evaluate_thesis",
    "parse_json_response",
    "run_analysis",
]
