# Implementation Plan: Core LLM Metrics (Task 12.2.6)

**Task ID**: 12.2.6  
**Depends On**: 12.2.5 (Package skeleton complete)  
**Status**: In Progress  
**Complexity**: High  
**Author**: A1  
**Created**: 2026-01-12  

---

## 1. Scope

Implement **production-ready core metrics** for the quivra-llm package, building on the skeleton created in Task 12.2.5.

### Already Completed (Task 12.2.5)
- ✅ Package structure: `packages/quivra-llm/src/quivra_llm/`
- ✅ Base provider abstraction: `base.py` with `LLMProvider` ABC
- ✅ OpenAI provider: `providers/openai_provider.py`
- ✅ Basic quality metrics: `response_length`, `response_completeness`, `json_validity`
- ✅ Basic performance metrics: `latency_check`, `token_count`, `cost_estimate`
- ✅ Text utilities: `truncate_text`, `extract_json_from_markdown`, `clean_llm_output`
- ✅ Comprehensive tests for all above functions

### To Implement (Task 12.2.6)
Focus on **semantic analysis** and **consistency metrics** that require LLM/embedding integration.

---

## 2. Metrics to Implement

### Priority 1: Embedding-Based Metrics (Must Have)

#### 2.1 `response_relevance` - Semantic similarity between query and response
```python
def response_relevance(
    df: pl.LazyFrame,
    query_column: str,
    response_column: str,
    model: str = "all-MiniLM-L6-v2",
) -> float:
    """Calculate average semantic similarity between queries and responses.
    
    Uses sentence-transformers to embed both query and response,
    then computes cosine similarity.
    
    Returns:
        Average cosine similarity (0-1) across all rows
    """
```

**Implementation Details:**
- Use `sentence-transformers` library (optional dependency)
- Cache embeddings to avoid recomputation
- Return average similarity score
- Handle empty DataFrames gracefully

#### 2.2 `semantic_consistency` - Measure response variation across similar inputs
```python
def semantic_consistency(
    df: pl.LazyFrame,
    response_column: str,
    group_column: str,
    model: str = "all-MiniLM-L6-v2",
    threshold: float = 0.8,
) -> float:
    """Measure how consistent responses are for similar inputs.
    
    Groups by group_column and computes within-group embedding variance.
    
    Returns:
        Ratio of response groups with high internal consistency (>threshold)
    """
```

**Use Case:** Detect when the same question gets different answers.

### Priority 2: LLM-as-Judge Metrics (Should Have)

#### 2.3 `hallucination_check` - Detect unsupported claims using LLM evaluation
```python
def hallucination_check(
    df: pl.LazyFrame,
    response_column: str,
    context_column: str,
    provider: LLMProvider,
) -> pl.LazyFrame:
    """Check if responses are grounded in provided context.
    
    Uses LLM-as-judge to evaluate: "Is this response supported by the context?"
    
    Returns:
        DataFrame with hallucination_score column (0 = grounded, 1 = hallucinated)
    """
```

**Implementation Details:**
- Use simple prompt: "Does the response contradict or add unsupported info?"
- Parse LLM response for YES/NO
- Return per-row scores
- Support batch processing

#### 2.4 `guideline_compliance` - Check responses against custom guidelines
```python
def guideline_compliance(
    df: pl.LazyFrame,
    response_column: str,
    guidelines: list[str],
    provider: LLMProvider,
) -> dict[str, float]:
    """Check if responses follow specific guidelines.
    
    For each guideline, uses LLM to evaluate compliance.
    
    Returns:
        Dict mapping guideline to compliance ratio
    """
```

### Priority 3: Advanced Quality Metrics (Could Have)

#### 2.5 `response_coherence` - Measure logical flow and readability
```python
def response_coherence(
    df: pl.LazyFrame,
    response_column: str,
    method: str = "perplexity",  # or "readability"
) -> float:
    """Assess response quality via coherence scoring.
    
    Methods:
    - perplexity: Use small language model to score text likelihood
    - readability: Use Flesch-Kincaid readability scores
    
    Returns:
        Average coherence score (0-1, higher is better)
    """
```

#### 2.6 `format_compliance` - Validate against expected output structure
```python
def format_compliance(
    df: pl.LazyFrame,
    response_column: str,
    format_type: str,  # "json", "yaml", "markdown", "python"
    schema: dict | None = None,
) -> float:
    """Check if responses match expected format.
    
    Returns:
        Ratio of responses matching the format
    """
```

---

## 3. Implementation Strategy

### Phase 1: Embedding Utilities (Day 1)
1. Create `embeddings.py` module
2. Implement `EmbeddingModel` wrapper class
   - Lazy loading of sentence-transformers
   - Caching mechanism
   - Batch encoding support
3. Add utility functions:
   - `cosine_similarity(vec1, vec2)`
   - `compute_embeddings(texts, model)`
   - `embedding_variance(embeddings)`

### Phase 2: Core Semantic Metrics (Day 2)
1. Implement `response_relevance` using embeddings
2. Implement `semantic_consistency` using embeddings
3. Add comprehensive tests with mocked embeddings
4. Document usage examples

### Phase 3: LLM-as-Judge Metrics (Day 3)
1. Implement `hallucination_check`
2. Implement `guideline_compliance`
3. Create prompt templates in `prompts.py`
4. Add tests with mocked LLM responses
5. Document best practices for prompt engineering

### Phase 4: Advanced Quality Metrics (Day 4)
1. Implement `response_coherence`
2. Implement `format_compliance`
3. Add integration tests
4. Performance benchmarking

---

## 4. Dependencies

### Required (for core metrics)
```toml
[project.optional-dependencies]
embeddings = [
    "sentence-transformers>=2.2.0",
    "torch>=2.0.0",  # Required by sentence-transformers
]
```

### For LLM-as-Judge
```toml
llm-judge = [
    "quivra-llm[embeddings]",
    "openai>=1.0.0",  # Already in extras
]
```

---

## 5. Testing Strategy

### Unit Tests
- Test each metric with synthetic data
- Mock embedding models to avoid downloading large models
- Mock LLM API calls to avoid costs
- Test edge cases: empty DataFrames, missing columns, null values

### Integration Tests
- End-to-end test with real (small) embedding model
- Test with actual OpenAI API (using cheap model, gpt-3.5-turbo)
- Test caching mechanisms
- Test error handling for API failures

### Performance Tests
- Benchmark embedding computation on 1000 rows
- Measure memory usage with large batches
- Test caching effectiveness

---

## 6. Documentation

### API Documentation
- Add comprehensive docstrings with examples
- Document all parameters and return types
- Add "See Also" sections linking related metrics

### User Guide
- Create `docs/LLM_METRICS.md`
- Add examples for common use cases:
  - RAG pipeline validation
  - Chatbot response quality
  - Content safety checks
- Document performance considerations

### Examples
- Add `examples/llm/` directory with:
  - `rag_validation.yaml` - RAG pipeline example
  - `chatbot_quality.yaml` - Chatbot QA example
  - `content_safety.yaml` - Safety checks example

---

## 7. Success Criteria

- [ ] All Priority 1 metrics implemented and tested
- [ ] All Priority 2 metrics implemented and tested
- [ ] At least 2 Priority 3 metrics implemented
- [ ] 90%+ test coverage
- [ ] Documentation complete with examples
- [ ] Performance benchmarks documented
- [ ] Zero regression in existing tests

---

## 8. Non-Goals (Deferred to Later Tasks)

- Safety metrics (toxicity, PII) - separate package
- RAG-specific metrics (retrieval quality) - requires context
- Real-time streaming metrics - Phase 2
- Multi-language support - Phase 2

---

## 9. Timeline

- **Day 1**: Embedding utilities + response_relevance
- **Day 2**: Semantic consistency + tests
- **Day 3**: LLM-as-judge metrics
- **Day 4**: Advanced metrics + documentation
- **Day 5**: Integration testing + polish

**Total**: ~5 days for complete implementation
