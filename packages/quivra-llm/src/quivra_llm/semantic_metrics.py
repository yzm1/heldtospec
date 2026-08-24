"""Semantic similarity metrics using embeddings."""

import polars as pl

from .embeddings import EmbeddingModel, compute_centroid, pairwise_cosine_similarity


def response_relevance(
    df: pl.LazyFrame,
    query_column: str,
    response_column: str,
    model: str = "all-MiniLM-L6-v2",
) -> float:
    """Calculate average semantic similarity between queries and responses.

    Uses sentence-transformers to compute embeddings and cosine similarity.

    Args:
        df: DataFrame with queries and responses
        query_column: Column containing user queries/prompts
        response_column: Column containing LLM responses
        model: Sentence-transformer model name

    Returns:
        Average cosine similarity (0-1) across all query-response pairs
    """
    # Collect data
    data = df.select([query_column, response_column]).collect()

    if data.height == 0:
        return 0.0

    queries = data[query_column].to_list()
    responses = data[response_column].to_list()

    # Convert None/null to empty strings
    queries = [str(q) if q is not None else "" for q in queries]
    responses = [str(r) if r is not None else "" for r in responses]

    # Encode
    encoder = EmbeddingModel(model)
    query_embeddings = encoder.encode(queries)
    response_embeddings = encoder.encode(responses)

    # Compute pairwise similarities
    similarities = pairwise_cosine_similarity(query_embeddings, response_embeddings)

    return float(similarities.mean())


def semantic_consistency(
    df: pl.LazyFrame,
    response_column: str,
    group_column: str,
    model: str = "all-MiniLM-L6-v2",
    threshold: float = 0.8,
) -> float:
    """Measure response consistency within groups.

    Groups responses by group_column and checks if responses within each
    group are semantically similar (>threshold cosine similarity to centroid).

    Args:
        df: DataFrame with responses
        response_column: Column containing LLM responses
        group_column: Column to group by (e.g., question_id)
        model: Sentence-transformer model name
        threshold: Minimum similarity to centroid to be considered consistent

    Returns:
        Ratio of groups with high internal consistency (0-1)
    """
    # Collect data
    data = df.select([group_column, response_column]).collect()

    if data.height == 0:
        return 0.0

    encoder = EmbeddingModel(model)
    consistent_groups = 0
    total_groups = 0

    # Process each group
    for _group_name, group_df in data.group_by(group_column):
        responses = group_df[response_column].to_list()
        responses = [str(r) if r is not None else "" for r in responses]

        # Need at least 2 responses to measure consistency
        if len(responses) < 2:
            continue

        total_groups += 1

        # Encode responses
        embeddings = encoder.encode(responses)

        # Compute centroid
        centroid = compute_centroid(embeddings)

        # Compute similarities to centroid
        similarities = pairwise_cosine_similarity(
            embeddings, centroid.reshape(1, -1).repeat(len(embeddings), axis=0)
        )

        # Check if all responses are similar to centroid
        if (similarities >= threshold).all():
            consistent_groups += 1

    if total_groups == 0:
        return 0.0

    return float(consistent_groups / total_groups)


def embedding_drift(
    current_df: pl.LazyFrame,
    baseline_df: pl.LazyFrame,
    response_column: str,
    model: str = "all-MiniLM-L6-v2",
) -> dict[str, float]:
    """Detect semantic drift between current and baseline responses.

    Computes embedding centroids for both datasets and measures the distance.

    Args:
        current_df: Current DataFrame with responses
        baseline_df: Baseline DataFrame with responses
        response_column: Column containing responses
        model: Sentence-transformer model name

    Returns:
        Dict with:
        - centroid_distance: Cosine distance between centroids (0-2, lower is better)
        - variance_ratio: Current variance / baseline variance
    """
    encoder = EmbeddingModel(model)

    # Collect current responses
    current_data = current_df.select([response_column]).collect()
    current_responses = current_data[response_column].to_list()
    current_responses = [str(r) if r is not None else "" for r in current_responses]

    # Collect baseline responses
    baseline_data = baseline_df.select([response_column]).collect()
    baseline_responses = baseline_data[response_column].to_list()
    baseline_responses = [str(r) if r is not None else "" for r in baseline_responses]

    if len(current_responses) == 0 or len(baseline_responses) == 0:
        return {"centroid_distance": 0.0, "variance_ratio": 1.0}

    # Encode
    current_embeddings = encoder.encode(current_responses)
    baseline_embeddings = encoder.encode(baseline_responses)

    # Compute centroids
    current_centroid = compute_centroid(current_embeddings)
    baseline_centroid = compute_centroid(baseline_embeddings)

    # Compute distance (1 - cosine_similarity converts to distance)
    from .embeddings import cosine_similarity

    centroid_similarity = cosine_similarity(current_centroid, baseline_centroid)
    centroid_distance = 1.0 - centroid_similarity

    # Compute variance ratio
    from .embeddings import embedding_variance

    current_variance = embedding_variance(current_embeddings)
    baseline_variance = embedding_variance(baseline_embeddings)

    variance_ratio = (
        current_variance / baseline_variance if baseline_variance > 0 else 1.0
    )

    return {
        "centroid_distance": float(centroid_distance),
        "variance_ratio": float(variance_ratio),
    }
