"""HeldToSpec LLM Metrics Package.

Provides metrics for validating LLM outputs, including:
- Response quality (length, completeness, format)
- Performance tracking (latency, cost, tokens)
- Semantic similarity (embeddings-based)
- LLM-as-judge (configurable evaluation with LLMs)
- Safety and compliance (coming in v0.2)
- Consistency checks (embedding drift)
"""

from .base import LLMProvider
from .llm_judge import (
    PROMPT_TEMPLATES,
    llm_binary_judge,
    llm_judge,
    llm_multi_criteria_judge,
)
from .performance_metrics import (
    cost_estimate,
    latency_check,
    token_count,
)
from .providers import OpenAIProvider
from .quality_metrics import (
    json_validity,
    response_completeness,
    response_length,
)
from .reasoning_checks import ReasoningQualityAssessmentLLM
from .semantic_metrics import (
    embedding_drift,
    response_relevance,
    semantic_consistency,
)
from .utils import clean_llm_output, extract_json_from_markdown, truncate_text

__version__ = "0.1.0"

__all__ = [
    # Base classes
    "LLMProvider",
    # Providers
    "OpenAIProvider",
    # Quality metrics
    "response_length",
    "response_completeness",
    "json_validity",
    # Performance metrics
    "latency_check",
    "token_count",
    "cost_estimate",
    # Semantic metrics
    "response_relevance",
    "semantic_consistency",
    "embedding_drift",
    # LLM-as-judge (general purpose)
    "llm_judge",
    "llm_binary_judge",
    "llm_multi_criteria_judge",
    "PROMPT_TEMPLATES",
    # Legacy
    "ReasoningQualityAssessmentLLM",
    # Utils
    "truncate_text",
    "extract_json_from_markdown",
    "clean_llm_output",
]
