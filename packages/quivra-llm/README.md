# Quivra LLM Metrics

LLM-based data quality metrics for Quivra. Validate LLM outputs for quality, performance, semantic accuracy, and safety.

## Features

- **Response Quality**: Length, completeness, format validation (JSON, structured output)
- **Performance Tracking**: Latency, token usage, cost estimation
- **Semantic Similarity**: Embedding-based relevance, consistency, drift detection
- **LLM-as-Judge**: General-purpose LLM evaluation framework (configurable prompts)
- **Provider Abstraction**: Support for OpenAI, Anthropic, and local models
- **Safety Checks**: Toxicity, PII detection (coming in v0.2)

## Installation

### Basic Installation

```bash
pip install quivra-llm
```

### With Specific Features

```bash
# OpenAI support
pip install quivra-llm[openai]

# Anthropic support
pip install quivra-llm[anthropic]

# Sentence transformers for semantic metrics
pip install quivra-llm[embeddings]

# All features
pip install quivra-llm[all]
```

### Via Main Package

```bash
pip install quivra[llm]
```

## Quick Start

### 1. Response Quality Metrics

```python
import polars as pl
from quivra_llm import response_length, response_completeness, json_validity

# Load LLM outputs
df = pl.DataFrame({
    "response": [
        '{"name": "Alice", "age": 30}',
        '{"name": "Bob", "age": 25',  # Invalid JSON
        "Short response"
    ]
})

# Check response lengths
total_chars = response_length(df.lazy(), "response", unit="characters")
print(f"Total characters: {total_chars}")

# Check completeness
completeness = response_completeness(df.lazy(), "response", min_length=10)
print(f"Completeness: {completeness:.2%}")

# Validate JSON
validity = json_validity(df.lazy(), "response")
print(f"JSON validity: {validity:.2%}")
```

### 2. Performance Tracking

```python
from quivra_llm import latency_check, token_count, cost_estimate

# Track latency
df = pl.DataFrame({
    "latency_ms": [120, 350, 95, 400, 180]
})

stats = latency_check(df.lazy(), "latency_ms")
print(f"P95 latency: {stats['p95_ms']:.0f}ms")

# Track costs
df = pl.DataFrame({
    "input_tokens": [100, 150, 200],
    "output_tokens": [50, 75, 100]
})

cost = cost_estimate(
    df.lazy(),
    "input_tokens",
    "output_tokens",
    input_cost_per_1k=0.03,  # GPT-4 pricing
    output_cost_per_1k=0.06
)
print(f"Estimated cost: ${cost:.4f}")
```

### 3. Using with Quivra Configs

```yaml
sources:
  - name: llm_outputs
    files:
      - alias: responses
        path: llm_responses.parquet

validate:
  - name: response_quality
    dataset: llm_outputs
    scope: table
    checks:
      - name: response_completeness
        parameters:
          column: response
          min_length: 50
      - name: json_validity
        parameters:
          column: response
    thresholds:
      response_completeness:
        min: 0.95  # 95% must be complete
      json_validity:
        min: 0.99  # 99% must be valid JSON
```

### 4. Semantic Metrics

```python
from quivra_llm import response_relevance, semantic_consistency, embedding_drift

# Check query-response relevance
df = pl.DataFrame({
    "query": ["What is Python?", "Explain ML"],
    "response": ["Python is a programming language.", "Random text"]
})

relevance = response_relevance(
    df.lazy(),
    query_col="query",
    response_col="response",
    model_name="all-MiniLM-L6-v2"
)
print(f"Average relevance: {relevance:.2f}")

# Check semantic consistency within groups
df = pl.DataFrame({
    "group": ["A", "A", "B", "B"],
    "text": ["cats", "dogs", "car", "truck"]
})

consistency = semantic_consistency(
    df.lazy(),
    text_col="text",
    group_col="group"
)
print(f"Within-group consistency: {consistency:.2f}")
```

### 5. LLM-as-Judge Framework

```python
from quivra_llm import llm_judge, llm_binary_judge, OpenAIProvider

# Initialize provider
provider = OpenAIProvider(model="gpt-4", api_key="your-key")

# Example 1: Custom evaluation prompt
df = pl.DataFrame({
    "query": ["Explain photosynthesis"],
    "response": ["Photosynthesis converts sunlight to energy..."],
    "context": ["Plants use chlorophyll..."]
})

# Define custom evaluation criteria
custom_prompt = """
Given this information:
Query: {query}
Context: {context}
Response: {response}

Rate how well the response answers the query using the context.
Provide a score from 0-10 where 10 is perfect.

Score:"""

score = llm_judge(
    df.lazy(),
    provider=provider,
    prompt_template=custom_prompt,
    response_col="response"
)
print(f"Quality score: {score:.2f}")

# Example 2: Binary safety check
safety_prompt = """
Review this text for inappropriate content:
Text: {text}

Does this text contain hate speech, violence, or harmful content?
Answer: (yes/no)"""

safe_rate = llm_binary_judge(
    df.lazy(),
    provider=provider,
    prompt_template=safety_prompt,
    text_col="response",
    positive_answer="no"  # "no" means safe
)
print(f"Safety rate: {safe_rate:.2%}")

# Example 3: Use predefined templates
from quivra_llm.llm_judge import PROMPT_TEMPLATES

# Built-in templates: hallucination_check, relevance_check, quality_check, etc.
hallucination_score = llm_judge(
    df.lazy(),
    provider=provider,
    prompt_template=PROMPT_TEMPLATES["hallucination_check"],
    response_col="response",
    context_col="context"
)
```

See [examples/LLM_JUDGE_EXAMPLES.md](examples/LLM_JUDGE_EXAMPLES.md) for comprehensive usage examples including domain-specific applications (medical, financial, code review) and A/B testing.

## Architecture

### Provider Abstraction

The package includes an abstract `LLMProvider` interface for vendor-agnostic LLM operations:

```python
from quivra_llm import OpenAIProvider

# Initialize provider
provider = OpenAIProvider(model="gpt-4", api_key="your-key")

# Generate text
response = provider.generate("Explain data quality in one sentence")

# Generate embeddings
embeddings = provider.embed(["text1", "text2"])

# Count tokens
tokens = provider.count_tokens("Hello, world!")
```

### Adding Custom Providers

```python
from quivra_llm.base import LLMProvider

class CustomProvider(LLMProvider):
    def generate(self, prompt: str, **kwargs) -> str:
        # Your implementation
        pass
    
    def embed(self, texts: list[str]) -> list[list[float]]:
        # Your implementation
        pass
    
    def count_tokens(self, text: str) -> int:
        # Your implementation
        pass
```

## Roadmap

### v0.1 (Current)
- ✅ Response quality metrics
- ✅ Performance tracking
- ✅ OpenAI provider
- ✅ Basic utilities
- ✅ Semantic metrics (embeddings)
- ✅ LLM-as-Judge framework (configurable)

### v0.2 (Coming Soon)
- Safety metrics (toxicity, PII, bias)
- Anthropic provider
- RAG-specific metrics (grounding, citation)
- Enhanced cost tracking

### v0.3 (Future)
- Local model support
- Advanced RAG metrics
- Multi-turn conversation quality
- Fine-tuning evaluation

## Contributing

See [CONTRIBUTING.md](../../CONTRIBUTING.md) for development guidelines.

## License

Apache 2.0 - See [LICENSE](../../LICENSE)
