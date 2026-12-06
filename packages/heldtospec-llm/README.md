# HeldToSpec LLM metrics

`heldtospec-llm` provides Python helpers for evaluating LLM response datasets with
Polars. It includes response-quality and performance summaries, embedding-based
comparisons, configurable LLM-as-judge functions, and an OpenAI provider.

## Installation

```bash
# From the repository root
pip install -e .
pip install -e packages/heldtospec-llm
pip install -e 'packages/heldtospec-llm[openai]'      # OpenAI provider and token counting
pip install -e 'packages/heldtospec-llm[embeddings]'  # sentence-transformers metrics
```

Embedding metrics require Python 3.11 or later to install a patched version
of their dependency stack. On Python 3.10, the `all` extra installs the OpenAI
dependencies.

## Response quality

```python
import polars as pl
from heldtospec_llm import json_validity, response_completeness, response_length

df = pl.DataFrame(
    {
        "response": [
            '{"name": "Alice", "age": 30}',
            '{"name": "Bob", "age": 25',
            "Short response",
        ]
    }
).lazy()

print(response_length(df, "response", unit="characters"))
print(response_completeness(df, "response", min_length=10))
print(json_validity(df, "response"))
```

`response_completeness` and `json_validity` return ratios from 0.0 to 1.0.

## Performance and cost summaries

```python
from heldtospec_llm import cost_estimate, latency_check, token_count

usage = pl.DataFrame(
    {
        "latency_ms": [120, 350, 95],
        "input_tokens": [100, 150, 200],
        "output_tokens": [50, 75, 100],
    }
).lazy()

print(latency_check(usage, "latency_ms"))
print(token_count(usage, "input_tokens", "output_tokens"))
print(
    cost_estimate(
        usage,
        "input_tokens",
        "output_tokens",
        input_cost_per_1k=0.03,
        output_cost_per_1k=0.06,
    )
)
```

Pass pricing explicitly for the model and billing period you use; the package
does not fetch live provider pricing.

## Embedding metrics

Install the `embeddings` extra before using these functions:

```python
from heldtospec_llm import response_relevance, semantic_consistency

responses = pl.DataFrame(
    {
        "query": ["What is Python?", "Explain ML"],
        "response": ["Python is a programming language.", "ML learns patterns."],
        "group": ["programming", "programming"],
    }
).lazy()

relevance = response_relevance(
    responses,
    query_column="query",
    response_column="response",
)
consistency = semantic_consistency(
    responses,
    response_column="response",
    group_column="group",
)
```

`embedding_drift(current_df, baseline_df, response_column)` compares two
datasets and returns centroid and distribution drift statistics.

## LLM-as-judge

Install the OpenAI extra and provide credentials using the client arguments or
`OPENAI_API_KEY`:

```python
from heldtospec_llm import OpenAIProvider, llm_judge

provider = OpenAIProvider(model="gpt-4o-mini")
prompt = "Rate this response from 0 to 10: {response}\nScore:"

judged = llm_judge(
    responses,
    response_column="response",
    provider=provider,
    judge_prompt_template=prompt,
)
print(judged.collect())
```

`llm_binary_judge` returns the ratio of positive decisions, and
`llm_multi_criteria_judge` evaluates a mapping of named prompt templates. See
[LLM judge examples](examples/LLM_JUDGE_EXAMPLES.md) for more patterns.

## Provider interface

`LLMProvider` defines three methods: `generate`, `embed`, and `count_tokens`.
The bundled implementation is `OpenAIProvider`; custom providers can implement
the same abstract interface.

## HeldToSpec registry integration

Installing the package exposes its decorated metrics through the
`heldtospec.metrics` entry-point group. The registered checks are
`reasoning_quality_assessment_llm` and `reasoning_consistency_heuristic`; the
other functions documented above are direct Python APIs.

## Contributing and license

See the repository [contribution guide](../../CONTRIBUTING.md). The package is
licensed under Apache 2.0; see the repository [LICENSE](../../LICENSE).
