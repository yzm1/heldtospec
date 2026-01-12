# Quivra LLM Metrics

LLM-based data quality metrics for Quivra. Validate LLM outputs for quality, performance, safety, and consistency.

## Features

- **Response Quality**: Length, completeness, format validation (JSON, structured output)
- **Performance Tracking**: Latency, token usage, cost estimation
- **Provider Abstraction**: Support for OpenAI, Anthropic, and local models
- **Safety Checks**: Toxicity, PII detection, bias monitoring (coming in v0.2)
- **Consistency**: Response variance, semantic drift (coming in v0.2)

## Installation

### Basic Installation

```bash
pip install quivra-llm
```

### With Specific Providers

```bash
# OpenAI support
pip install quivra-llm[openai]

# Anthropic support
pip install quivra-llm[anthropic]

# Sentence transformers for embeddings
pip install quivra-llm[embeddings]

# All providers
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

### v0.2 (Coming Soon)
- Safety metrics (toxicity, PII, bias)
- Consistency metrics (semantic drift, variance)
- Anthropic provider
- RAG-specific metrics (grounding, citation)
- Hallucination detection (LLM-as-a-Judge)

### v0.3 (Future)
- Local model support
- Embedding drift detection
- Guideline compliance checks
- Advanced RAG metrics

## Contributing

See [CONTRIBUTING.md](../../CONTRIBUTING.md) for development guidelines.

## License

Apache 2.0 - See [LICENSE](../../LICENSE)
