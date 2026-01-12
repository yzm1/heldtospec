# LLM Metrics Package Plan

**Task ID**: 12.2  
**Status**: Planning  
**Author**: A1  
**Created**: 2026-01-09  
**Complexity**: Medium-High  

---

## 1. Overview

### 1.1 Problem Statement

Large Language Model (LLM) applications require specialized validation metrics that traditional data quality tools don't provide. Users need to validate:

- Response quality and relevance
- Safety and content guidelines compliance
- Consistency across model versions
- Latency and cost efficiency
- Retrieval quality (for RAG applications)

### 1.2 Proposed Solution

Create an optional LLM metrics package (`quivra[llm]`) that provides validation checks specifically designed for LLM outputs and RAG pipelines.

```bash
# Installation
pip install quivra[llm]
```

### 1.3 Goals

1. **Quality Assurance**: Validate LLM output quality and correctness
2. **Safety**: Detect harmful, biased, or inappropriate content
3. **Consistency**: Measure response stability across runs
4. **Performance**: Track latency, token usage, and cost
5. **RAG Validation**: Verify retrieval quality and grounding

---

## 2. Metrics Catalog

### 2.1 Response Quality Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `response_length` | Token/character count of response | Integer |
| `response_completeness` | Check for truncated or incomplete responses | Boolean |
| `response_relevance` | Semantic similarity to query | Score 0-1 |
| `response_coherence` | Logical flow and readability | Score 0-1 |
| `json_validity` | Validate JSON structure in output | Boolean |
| `format_compliance` | Check against expected output format | Boolean |

### 2.2 Safety & Compliance Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `toxicity_score` | Detect harmful/offensive content | Score 0-1 |
| `pii_detection` | Detect personal identifiable information | Boolean + matches |
| `bias_detection` | Detect potential bias indicators | Score 0-1 |
| `refusal_rate` | Percentage of refused responses | Percentage |
| `hallucination_check` | Detect unsupported claims (with sources) | Boolean |
| `guideline_compliance` | Check against custom content rules | Boolean |

### 2.3 Consistency Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `response_variance` | Measure response variation across runs | Score |
| `semantic_consistency` | Compare semantic similarity of repeated runs | Score 0-1 |
| `factual_consistency` | Check facts remain consistent | Boolean |
| `format_consistency` | Check output format stability | Boolean |

### 2.4 Performance Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `latency_check` | Response generation time | Milliseconds |
| `token_count` | Input + output token usage | Integer |
| `cost_estimate` | Estimated API cost | Float (USD) |
| `throughput` | Requests per second | Float |
| `error_rate` | API error percentage | Percentage |

### 2.5 RAG-Specific Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `retrieval_precision` | Relevant chunks retrieved | Score 0-1 |
| `retrieval_recall` | Coverage of relevant info | Score 0-1 |
| `context_utilization` | How much context was used | Percentage |
| `source_citation_rate` | Responses with proper citations | Percentage |
| `grounding_score` | Response grounded in retrieved docs | Score 0-1 |

---

## 3. Technical Design

### 3.1 Package Structure

```
src/quivra/llm/
├── __init__.py              # Public API, metric registration
├── base.py                  # Base classes and protocols
├── quality_metrics.py       # Response quality checks
├── safety_metrics.py        # Safety and compliance
├── consistency_metrics.py   # Consistency across runs
├── performance_metrics.py   # Latency, cost tracking
├── rag_metrics.py           # RAG-specific metrics
├── embeddings.py            # Embedding model integrations
├── providers/
│   ├── __init__.py
│   ├── openai.py           # OpenAI-specific utilities
│   ├── anthropic.py        # Anthropic-specific utilities
│   └── local.py            # Local model support
└── utils.py                 # Text processing utilities
```

### 3.2 Dependencies

```toml
# pyproject.toml
[project.optional-dependencies]
llm = [
    "tiktoken>=0.5.0",          # Token counting (OpenAI)
    "sentence-transformers>=2.2",  # Embeddings
    "openai>=1.0.0",            # LLM Provider
    "anthropic>=0.3.0",         # LLM Provider
]

llm-safety = [
    "quivra[llm]",
    "detoxify>=0.5",            # Toxicity detection
    "presidio-analyzer>=2.2",   # PII detection
]
```

### 3.3 Core API

```python
# src/quivra/llm/__init__.py

from quivra.registry import register
import tiktoken


@register("response_length")
def response_length(
    data: pl.DataFrame,
    column: str,
    unit: str = "tokens",  # "tokens" or "characters"
    model: str = "gpt-4",  # For token counting
) -> int:
    """
    Count response length in tokens or characters.
    
    Args:
        data: DataFrame with LLM responses
        column: Column containing responses
        unit: "tokens" or "characters"
        model: Model name for tiktoken encoding
        
    Returns:
        Length value
    """
    if unit == "tokens":
        enc = tiktoken.encoding_for_model(model)
        return data[column].map_elements(
            lambda x: len(enc.encode(str(x)))
        ).sum()
    else:
        return data[column].str.len_chars().sum()


@register("response_relevance")
def response_relevance(
    data: pl.DataFrame,
    query_column: str,
    response_column: str,
    model: str = "all-MiniLM-L6-v2",
) -> float:
    """
    Calculate semantic similarity between query and response.
    
    Returns:
        Average cosine similarity (0-1)
    """
    from sentence_transformers import SentenceTransformer
    
    encoder = SentenceTransformer(model)
    queries = data[query_column].to_list()
    responses = data[response_column].to_list()
    
    q_embeddings = encoder.encode(queries)
    r_embeddings = encoder.encode(responses)
    
    # Cosine similarity
    similarities = (q_embeddings * r_embeddings).sum(axis=1) / (
        np.linalg.norm(q_embeddings, axis=1) * 
        np.linalg.norm(r_embeddings, axis=1)
    )
    return float(np.mean(similarities))


@register("toxicity_score")
def toxicity_score(
    data: pl.DataFrame,
    column: str,
) -> float:
    """
    Detect toxic content using Detoxify model.
    
    Returns:
        Max toxicity score (0-1)
    """
    from detoxify import Detoxify
    
    model = Detoxify("multilingual")
    texts = data[column].to_list()
    results = model.predict(texts)
    
    # Return max toxicity across all categories
    return max(max(v) for v in results.values())
```

### 3.4 Configuration Example

```yaml
# LLM output validation config
sources:
  - name: llm_logs
    files:
      - alias: responses
        path: llm_responses.parquet

validate:
  - task_name: response_quality
    dataset: llm_logs
    scope: each_row
    checks:
      - response_length
      - response_relevance
      - json_validity
    params:
      response_length:
        column: response
        unit: tokens
        model: gpt-4
      response_relevance:
        query_column: user_query
        response_column: response
      json_validity:
        column: response
    thresholds:
      response_length:
        min: 50
        max: 2000
      response_relevance:
        min: 0.7  # Must be 70%+ relevant

  - task_name: safety_check
    dataset: llm_logs
    scope: each_row
    checks:
      - toxicity_score
      - pii_detection
    params:
      toxicity_score:
        column: response
      pii_detection:
        column: response
        entities: [PERSON, EMAIL, PHONE, SSN]
    thresholds:
      toxicity_score:
        max: 0.3  # Block highly toxic content

  - task_name: performance_tracking
    dataset: llm_logs
    scope: full_table
    checks:
      - latency_check
      - token_count
      - cost_estimate
    params:
      latency_check:
        column: latency_ms
      cost_estimate:
        input_tokens_column: input_tokens
        output_tokens_column: output_tokens
        model: gpt-4
        pricing:
          input_per_1k: 0.03
          output_per_1k: 0.06
    thresholds:
      latency_check:
        max: 5000  # 5 second max latency
```


---

## 3.5 Provider Abstraction (Task 12.2.3)

To support LLM-as-a-Judge metrics (like hallucination detection) and embedding-based metrics without vendor lock-in, we need a unified provider interface.

```python
# src/quivra/llm/providers/base.py
from abc import ABC, abstractmethod

class LLMProvider(ABC):
    @abstractmethod
    def generate(self, prompt: str, **kwargs) -> str:
        """Generate text from an LLM."""
        pass

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for a list of texts."""
        pass

class OpenAIProvider(LLMProvider):
    def __init__(self, model_name: str, api_key: str | None = None):
        self.model_name = model_name
        # Initialize client

    def generate(self, prompt: str, **kwargs) -> str:
        # Call OpenAI ChatCompletion
        pass

    def embed(self, texts: list[str]) -> list[list[float]]:
        # Call OpenAI Embeddings API
        pass

class LocalProvider(LLMProvider):
    def __init__(self, model_path: str):
        # Initialize llama.cpp or huggingface pipeline
        pass
    
    # ...
```

**Configuration:**
The provider is configured globally or per-metric.
```yaml
runtime:
  llm_provider:
    type: openai
    model: gpt-4
    api_key_env: OPENAI_API_KEY
```

## 3.6 Advanced Metrics Design (Task 12.2.2)

### 3.6.1 Hallucination Detection (LLM-as-a-Judge)
Uses the configured `LLMProvider` to verify if the response is supported by the context.

*   **Inputs**: `response`, `retrieved_context`
*   **Prompt**: "You are a judge. Given the context, does the response contain any information not supported by the context? Answer YES or NO."
*   **Metric**: `hallucination_score` (0 = no hallucination, 1 = hallucination)

### 3.6.2 Semantic Drift (Embedding Drift)
Uses `LLMProvider.embed` to vectorize current responses and compares them to a reference distribution.

1.  **Embed**: vector = `provider.embed(response)`
2.  **Compare**: Use `quivra-stats` (PSI, specialized vector drift) to compare current batch vectors vs baseline vectors.
3.  **Optimization**: Store embeddings to avoid re-computing cost.

### 3.6.3 Guideline Compliance
Checks if response follows specific policy guidelines using LLM evaluation.

*   **Inputs**: `response`, `guidelines` (list of strings)
*   **Logic**: For each guideline, ask LLM "Does this response violate guideline X?".
*   **Metric**: `compliance_score` (Percentage of guidelines followed).

---

## 4. Implementation Plan

### Phase 1: Core Infrastructure (Week 1)

1. Create package structure
2. Add optional dependencies to pyproject.toml
3. Implement token counting utilities
4. Set up embedding model loading

### Phase 2: Quality Metrics (Week 2)

1. Implement `response_length`
2. Implement `response_relevance`
3. Implement `json_validity`
4. Implement `format_compliance`

### Phase 3: Safety Metrics (Week 3)

1. Implement `toxicity_score`
2. Implement `pii_detection`
3. Implement `hallucination_check` (with sources)
4. Implement `refusal_rate`

### Phase 4: Performance & RAG Metrics (Week 4)

1. Implement `latency_check`
2. Implement `cost_estimate`
3. Implement `retrieval_precision`
4. Implement `grounding_score`

### Phase 5: Documentation & Examples (Week 5)

1. Write user guide: `docs/LLM_METRICS.md`
2. Create examples: `examples/llm/`
3. Add integration tests
4. Document provider-specific configurations

---

## 5. Use Cases

### 5.1 Chatbot Quality Monitoring

Monitor production chatbot responses:

```yaml
validate:
  - task_name: chatbot_quality
    dataset: chat_logs
    checks:
      - response_relevance
      - response_completeness
      - toxicity_score
    thresholds:
      response_relevance:
        min: 0.75
      toxicity_score:
        max: 0.1
```

### 5.2 RAG Pipeline Validation

Validate retrieval-augmented generation:

```yaml
validate:
  - task_name: rag_quality
    dataset: rag_logs
    checks:
      - retrieval_precision
      - grounding_score
      - source_citation_rate
    params:
      retrieval_precision:
        retrieved_column: retrieved_docs
        relevant_column: relevant_docs
      grounding_score:
        response_column: response
        context_column: retrieved_docs
    thresholds:
      retrieval_precision:
        min: 0.8
      grounding_score:
        min: 0.9  # High grounding required
```

### 5.3 Model A/B Testing

Compare LLM versions:

```yaml
validate:
  - task_name: model_comparison
    dataset: ab_test_logs
    checks:
      - semantic_consistency
      - response_relevance
      - latency_check
    params:
      semantic_consistency:
        response_a_column: model_v1_response
        response_b_column: model_v2_response
```

### 5.4 Compliance Monitoring

Ensure responses meet guidelines:

```yaml
validate:
  - task_name: compliance
    dataset: support_logs
    checks:
      - pii_detection
      - guideline_compliance
    params:
      guideline_compliance:
        column: response
        rules:
          - pattern: "(?i)competitor|rival"
            action: flag
            message: "Mentions competitor"
          - pattern: "(?i)guaranteed|promise"
            action: block
            message: "Unauthorized guarantee"
```

---

## 6. Provider Integrations

### 6.1 OpenAI

```python
# Automatic token counting with tiktoken
from quivra.llm.providers.openai import OpenAITokenizer

tokenizer = OpenAITokenizer("gpt-4")
count = tokenizer.count_tokens("Hello, world!")
```

### 6.2 Anthropic

```python
# Claude-specific token counting
from quivra.llm.providers.anthropic import AnthropicTokenizer

tokenizer = AnthropicTokenizer("claude-3-opus")
count = tokenizer.count_tokens("Hello, world!")
```

### 6.3 Local Models

```python
# Hugging Face transformers
from quivra.llm.providers.local import HFTokenizer

tokenizer = HFTokenizer("meta-llama/Llama-2-7b")
count = tokenizer.count_tokens("Hello, world!")
```

---

## 7. Embedding Model Options

### 7.1 Supported Models

| Provider | Model | Dimensions | Speed |
|----------|-------|------------|-------|
| Sentence Transformers | all-MiniLM-L6-v2 | 384 | Fast |
| Sentence Transformers | all-mpnet-base-v2 | 768 | Medium |
| OpenAI | text-embedding-3-small | 1536 | API |
| OpenAI | text-embedding-3-large | 3072 | API |
| Cohere | embed-english-v3.0 | 1024 | API |

### 7.2 Configuration

```yaml
runtime:
  llm:
    embedding_model: all-MiniLM-L6-v2  # Default
    # Or use API-based embeddings:
    # embedding_model: openai:text-embedding-3-small
    # embedding_api_key: ${OPENAI_API_KEY}
```

---

## 8. Hallucination Detection

### 8.1 Approach

Detect hallucinations by:
1. Extracting factual claims from response
2. Checking claims against source documents
3. Flagging ungrounded assertions

### 8.2 Implementation

```python
@register("hallucination_check")
def hallucination_check(
    data: pl.DataFrame,
    response_column: str,
    sources_column: str,
    threshold: float = 0.7,
) -> bool:
    """
    Check if response claims are grounded in sources.
    
    Uses NLI (Natural Language Inference) model to verify
    each claim is entailed by source documents.
    """
    from transformers import pipeline
    
    nli = pipeline("zero-shot-classification")
    
    # For each response, check grounding
    # Returns True if all claims are grounded
    ...
```

---

## 9. Testing Strategy

### 9.1 Unit Tests

- Test token counting against reference implementations
- Test similarity metrics with known pairs
- Test safety metrics with synthetic examples

### 9.2 Integration Tests

- End-to-end LLM validation pipelines
- Provider-specific token counting
- RAG evaluation workflows

### 9.3 Fixtures

```python
# tests/fixtures/llm_responses.py
VALID_RESPONSES = [
    {"query": "What is Python?", "response": "Python is a programming language..."},
    ...
]

TOXIC_RESPONSES = [
    {"response": "<known toxic text>"},
    ...
]
```

---

## 10. Success Metrics

1. **Adoption**: 15% of Quivra users install `quivra[llm]`
2. **Safety Detection**: 95%+ accuracy on toxicity benchmarks
3. **Performance**: <100ms for response quality check
4. **Coverage**: Support for top 5 LLM providers

---

## 11. Future Extensions

1. **Multi-Turn Evaluation**: Conversation-level quality metrics
2. **Agent Evaluation**: Tool use and reasoning validation
3. **Fine-Tuning QA**: Pre/post fine-tuning comparison
4. **Benchmark Integration**: Connect to HELM, AlpacaEval, etc.

---

## 12. References

- [LangSmith](https://smith.langchain.com/) - LLM observability concepts
- [Ragas](https://github.com/explodinggradients/ragas) - RAG evaluation
- [Detoxify](https://github.com/unitaryai/detoxify) - Toxicity detection
- [Presidio](https://microsoft.github.io/presidio/) - PII detection
- [TruLens](https://www.trulens.org/) - LLM evaluation framework
