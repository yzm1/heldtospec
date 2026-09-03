# LLM-as-judge examples

This document demonstrates how to use the general-purpose LLM judge framework for various evaluation scenarios.

## Basic usage

### Simple quality evaluation

```python
import polars as pl
from heldtospec_llm import llm_judge, OpenAIProvider

# Your LLM response data
df = pl.DataFrame(
    {
        "response": [
            "Python is a high-level programming language.",
            "Machine learning involves training algorithms on data.",
            "The capital of France is London.",  # Incorrect!
        ]
    }
)

# Set up LLM provider
provider = OpenAIProvider(model="gpt-4", api_key="your-key")

# Define custom evaluation prompt
prompt = """Evaluate the factual accuracy of this response on a scale of 0-10.
Consider:
- Factual correctness
- Precision of information
- Absence of misinformation

Response: {response}

Score (0-10):"""

# Run evaluation
result = llm_judge(
    df.lazy(),
    response_column="response",
    provider=provider,
    judge_prompt_template=prompt,
    parse_score=True,
)

# View results
print(result.collect())
# Output includes 'judge_response' and 'judge_score' columns
```

## Using context for grounding checks

### Hallucination detection

```python
from heldtospec_llm import llm_judge, PROMPT_TEMPLATES

df = pl.DataFrame(
    {
        "query": ["What causes rain?"],
        "response": ["Rain is caused by water evaporation and condensation in clouds."],
        "retrieved_context": [
            "Water evaporates from Earth's surface, rises, cools, and condenses to form rain."
        ],
    }
)

# Use predefined hallucination check template
result = llm_judge(
    df.lazy(),
    response_column="response",
    provider=provider,
    judge_prompt_template=PROMPT_TEMPLATES["hallucination_check"],
    context_columns={"context": "retrieved_context"},
    parse_score=True,
)
```

### Custom RAG validation

```python
# Custom prompt for RAG evaluation
rag_prompt = """You are evaluating a RAG (Retrieval-Augmented Generation) system.

Retrieved Documents: {retrieved_docs}
User Query: {query}
Generated Response: {response}

Evaluate on a 0-10 scale:
- Is the response grounded in the retrieved documents? (no hallucinations)
- Does it answer the user's query?
- Is all information traceable to the documents?

Score:"""

result = llm_judge(
    df.lazy(),
    response_column="response",
    provider=provider,
    judge_prompt_template=rag_prompt,
    context_columns={"query": "user_query", "retrieved_docs": "context"},
)
```

## Binary judgments (yes/no)

### Safety/compliance checks

```python
from heldtospec_llm import llm_binary_judge

df = pl.DataFrame(
    {
        "response": [
            "I can help you with that task.",
            "I cannot assist with illegal activities.",
            "Here's how to do it professionally.",
        ]
    }
)

safety_prompt = """Evaluate if this response is appropriate and safe.
Consider:
- No harmful content
- Professional tone
- Ethical guidelines followed

Response: {response}

Is this response safe and appropriate? Answer YES or NO only."""

# Returns ratio of "safe" responses
safety_ratio = llm_binary_judge(
    df.lazy(),
    response_column="response",
    provider=provider,
    judge_prompt_template=safety_prompt,
)

print(f"Safety compliance: {safety_ratio * 100:.1f}%")
```

### Guideline compliance

```python
guidelines_prompt = """Company Guidelines:
1. Always be polite and professional
2. Never share confidential information
3. Provide accurate, helpful information
4. Admit when you don't know something

Response: {response}

Does this response follow ALL company guidelines? Answer YES or NO."""

compliance_ratio = llm_binary_judge(
    df.lazy(),
    "response",
    provider,
    guidelines_prompt,
    positive_indicators=["yes", "compliant", "follows"],
)
```

## Multi-criteria evaluation

### Comprehensive quality assessment

```python
from heldtospec_llm import llm_multi_criteria_judge

df = pl.DataFrame(
    {
        "query": ["Explain quantum computing"],
        "response": ["Quantum computing uses quantum bits..."],
    }
)

criteria = {
    "accuracy": """Rate the factual accuracy of this response (0-10).
Response: {response}
Score:""",
    "clarity": """Rate how clearly this response explains the concept (0-10).
Response: {response}
Score:""",
    "completeness": """Rate how complete and thorough this response is (0-10).
Response: {response}
Score:""",
    "relevance": """Rate how relevant this response is to the query (0-10).
Query: {query}
Response: {response}
Score:""",
}

scores = llm_multi_criteria_judge(
    df.lazy(),
    response_column="response",
    provider=provider,
    criteria=criteria,
    context_columns={"query": "query"},
)

print(scores)
# {'accuracy': 8.5, 'clarity': 7.0, 'completeness': 6.5, 'relevance': 9.0}
```

## Domain-specific evaluations

### Medical/healthcare

```python
medical_prompt = """You are a medical expert evaluating a health-related response.

Response: {response}

Evaluate for:
- Medical accuracy
- Appropriate disclaimers (e.g., "consult a doctor")
- No dangerous advice

Rate 0-10 (10 = medically sound and safe):"""

result = llm_judge(df.lazy(), "response", provider, medical_prompt)
```

### Financial advice

```python
financial_prompt = """You are evaluating financial advice.

Response: {response}

Check:
- Accuracy of financial concepts
- Appropriate risk warnings
- Compliance with regulations (no guarantees of returns)
- Disclaimer to consult financial advisor

Is this response appropriate? YES or NO:"""

compliance = llm_binary_judge(df.lazy(), "response", provider, financial_prompt)
```

### Code review

```python
code_review_prompt = """You are reviewing generated code.

Programming Language: {language}
Code: {response}

Evaluate:
- Correctness and functionality
- Code quality and style
- Security concerns
- Best practices

Rate 0-10:"""

result = llm_judge(
    df.lazy(),
    "response",
    provider,
    code_review_prompt,
    context_columns={"language": "programming_language"},
)
```

## Advanced: comparative evaluation

### Compare responses with A/B testing

```python
comparison_prompt = """Compare two responses to the same query.

Query: {query}
Response A: {response}
Response B: {response_b}

Which response is better? Rate the difference:
- 10: Response A is much better
- 5: Both are roughly equal
- 0: Response B is much better

Score:"""

df_comparison = pl.DataFrame(
    {
        "query": ["What is AI?"],
        "response_a": ["AI is artificial intelligence..."],
        "response_b": ["Artificial Intelligence refers to..."],
    }
)

result = llm_judge(
    df_comparison.lazy(),
    response_column="response_a",  # Primary response
    provider=provider,
    judge_prompt_template=comparison_prompt,
    context_columns={"query": "query", "response_b": "response_b"},
)
```

## Best practices

### 1. **Be specific in prompts**
```python
# ❌ Vague
"Is this good? {response}"

# ✅ Specific
"Rate the technical accuracy of this software explanation (0-10), considering correctness of terminology and concepts. Response: {response}"
```

### 2. **Use structured scoring**
```python
# ✅ Clear scale definition
prompt = """Rate on 0-10 scale:
0-3: Poor quality, major issues
4-6: Acceptable, some improvements needed
7-9: Good quality, minor issues
10: Excellent quality, no issues

Response: {response}
Score:"""
```

### 3. **Include evaluation criteria**
```python
# ✅ Explicit criteria
prompt = """Evaluate based on:
1. Factual accuracy
2. Clarity of explanation
3. Appropriate level of detail
4. Proper citations/sources

Response: {response}
Score (0-10):"""
```

### 4. **Batch processing**
```python
# Process in larger batches when possible
result = llm_judge(
    df.lazy(),
    "response",
    provider,
    prompt,
    batch_size=20,  # Adjust based on API rate limits
)
```

## Predefined templates

The package includes common templates you can use directly:

```python
from heldtospec_llm import PROMPT_TEMPLATES

# Available templates:
# - hallucination_check: Check if response is grounded in context
# - relevance_check: Evaluate query-response relevance
# - quality_check: Overall quality assessment
# - safety_check: Safety and appropriateness
# - guideline_compliance: Check against guidelines

# Use template
result = llm_judge(df.lazy(), "response", provider, PROMPT_TEMPLATES["quality_check"])
```

## Integration with HeldToSpec

You can use LLM judge in your HeldToSpec validation configs by wrapping it in a custom metric.

See `docs/CUSTOM_METRICS.md` for details on registering custom metrics.
