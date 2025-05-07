import polars as pl
from quivra.registry import register
from quivra.errors import MetricError
import re
from typing import Optional, Dict, Any

@register
class ReasoningQualityAssessmentLLM:
    """(EXPERIMENTAL) Uses LLM to rate reasoning quality (clarity, support, relevance). Returns avg score."""
    name = "reasoning_quality_assessment_llm"

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        # --- Requires LLM client setup (similar to hallucination proxy) ---
        # --- Placeholder Implementation ---
        from quivra.log import logger
        logger.warning(f"Metric '{self.name}' is experimental and requires LLM client setup.")

        if not df.columns: return None
        col_name = df.columns[0] # Expects column of reasoning text strings

        reasonings = df.select(pl.col(col_name)).drop_nulls().collect().to_series().to_list()
        if not reasonings: return {"avg_score": None, "count": 0}

        total_score = 0
        count = 0
        # Dummy logic: Score based on length (longer = better? simplistic!)
        for r in reasonings:
            if not isinstance(r, str) or not r.strip(): continue
            score = min(5, max(1, len(r) // 50)) # Score 1-5 based on length / 50
            total_score += score
            count += 1

        avg_score = round(total_score / count, 2) if count > 0 else None
        return {"avg_score": avg_score, "count": count}


@register
class ReasoningConsistencyHeuristic:
    """Checks for potential contradictions: high numeric score with uncertainty keywords in text."""
    name = "reasoning_consistency_heuristic"
    # Expects a DataFrame with two columns: 'score' (numeric) and 'reasoning' (text)
    # This structure needs to be created by the Quivra Dataset configuration (joining/selecting).

    uncertainty_keywords = [
        r'\b(may|might|could|possibly|potential|perhaps|unclear|uncertain|suggests?)\b',
        r'\b(lack of|limited|insufficient)\s+(data|evidence|proof|validation)\b',
        r'\b(further\s+(research|study|work|validation))\b',
        r'\b(difficult\s+to\s+assess|hard\s+to\s+say)\b'
    ]
    uncertainty_pattern = re.compile('|'.join(uncertainty_keywords), re.IGNORECASE)
    # Define 'high score' threshold (e.g., for TRL scores 1-9, maybe > 7 is high)
    high_score_threshold = 7.0

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        required_cols = ['score', 'reasoning']
        if not all(c in df.columns for c in required_cols):
             raise MetricError(f"Input for {self.name} must contain columns: {required_cols}")

        try:
            # Filter for high scores
            high_score_df = df.filter(
                pl.col('score').cast(pl.Float64, strict=False) >= self.high_score_threshold
            ).select(['reasoning']) # Only need reasoning text for these

            collected_reasonings = high_score_df.collect().get_column('reasoning').drop_nulls().to_list()
            
            high_score_count = df.filter(pl.col('score').cast(pl.Float64, strict=False) >= self.high_score_threshold).collect().height
            contradiction_count = 0

            for text in collected_reasonings:
                if isinstance(text, str) and self.uncertainty_pattern.search(text):
                    contradiction_count += 1
            
            contradiction_percent = (contradiction_count / high_score_count) * 100.0 if high_score_count > 0 else 0.0

            return {
                "high_score_count": high_score_count,
                "contradiction_keyword_count": contradiction_count,
                "contradiction_percent": round(contradiction_percent, 2)
            }
        except Exception as e:
            from quivra.log import logger
            logger.error(f"Error calculating {self.name}: {e}")
            return None