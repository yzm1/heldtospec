# API Documentation Tool Research

**Task**: 21.1.1 - Research Sphinx vs MkDocs for API docs generation

## Summary

**Recommendation**: Use **MkDocs** with **mkdocstrings** for Quivra's API documentation.

## Comparison

| Criteria | Sphinx | MkDocs |
|----------|--------|--------|
| **Language** | reStructuredText (RST) | Markdown |
| **Python API Docs** | autodoc (built-in) | mkdocstrings plugin |
| **Setup Complexity** | Higher (conf.py, RST learning curve) | Lower (YAML config) |
| **Theme Quality** | Read the Docs theme | Material theme (excellent) |
| **Build Speed** | Slower | Faster |
| **GitHub Pages** | Needs gh-pages branch | Built-in deploy command |
| **Community** | Older, scientific/enterprise | Growing, modern projects |
| **Extensions** | Very extensive | Good, focused |

## Recommendation Rationale

### Why MkDocs for Quivra

1. **Markdown-first**: All existing docs are Markdown, no conversion needed
2. **Material theme**: Modern, responsive, great UX
3. **mkdocstrings**: Excellent Python docstring extraction
4. **Simple config**: Single `mkdocs.yml` file
5. **GitHub integration**: `mkdocs gh-deploy` is one command
6. **Polars precedent**: Polars itself uses MkDocs with Material

### When Sphinx Would Be Better

- Heavy cross-referencing between API elements
- Need for domain-specific directives (math, C++ APIs)
- Existing RST documentation
- Integration with Read the Docs enterprise features

## Implementation Plan

### 1. Install Dependencies

```toml
# pyproject.toml - add to dev dependencies
[project.optional-dependencies]
docs = [
    "mkdocs>=1.5",
    "mkdocs-material>=9.0",
    "mkdocstrings[python]>=0.24",
    "mkdocs-autorefs",
]
```

### 2. Configuration

```yaml
# mkdocs.yml
site_name: Quivra Documentation
site_description: Data validation framework powered by Polars
site_url: https://yzm1.github.io/quivra/
repo_url: https://github.com/yzm1/quivra
repo_name: yzm1/quivra

theme:
  name: material
  palette:
    primary: indigo
    accent: amber
  features:
    - navigation.tabs
    - navigation.sections
    - search.suggest
    - content.code.copy

plugins:
  - search
  - mkdocstrings:
      handlers:
        python:
          options:
            show_source: true
            show_root_heading: true

nav:
  - Home: index.md
  - Getting Started: GETTING_STARTED.md
  - Configuration: CONFIG_REFERENCE.md
  - API Reference:
    - quivra: api/quivra.md
    - quivra.config: api/config.md
    - quivra.evaluator: api/evaluator.md
  - CLI: CLI.md
  - Metrics: METRICS.md
```

### 3. API Reference Pages

```markdown
<!-- docs/api/quivra.md -->
# quivra

::: quivra
    options:
      show_root_heading: true
      members:
        - RootConfig
        - load_config
        - run_pipeline
        - ExitCode
```

### 4. Build & Deploy

```bash
# Local preview
mkdocs serve

# Deploy to GitHub Pages
mkdocs gh-deploy
```

## Alternative: Sphinx with MyST

If we later need Sphinx features but want Markdown:

```python
# conf.py
extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
]
```

MyST allows Markdown files with Sphinx's power.

## Next Steps

1. Create `mkdocs.yml` in repository root
2. Add docs extra to pyproject.toml
3. Create API reference pages in `docs/api/`
4. Configure GitHub Actions for automatic deployment
5. Update README with documentation link

## References

- [MkDocs](https://www.mkdocs.org/)
- [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/)
- [mkdocstrings](https://mkdocstrings.github.io/)
- [Polars docs source](https://github.com/pola-rs/polars/tree/main/py-polars/docs)
