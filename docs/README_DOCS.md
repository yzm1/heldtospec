# Quivra Documentation

This directory contains the documentation for Quivra, built with [MkDocs Material](https://squidfunk.github.io/mkdocs-material/).

## Building the Docs

```bash
# Install dependencies
pip install "quivra[docs]"

# Or install directly
pip install mkdocs-material mkdocstrings[python] pymdown-extensions

# Build documentation
mkdocs build

# Serve locally with live reload
mkdocs serve

# Open in browser
open http://127.0.0.1:8000
```

## Deployment

```bash
# Deploy to GitHub Pages
mkdocs gh-deploy
```

## Structure

- **`index.md`** - Landing page
- **`GETTING_STARTED.md`** - Tutorial
- **`CONFIG_REFERENCE.md`** - YAML schema
- **`METRICS.md`** - Built-in metrics
- **`FEATURES.md`** - Feature overview
- **`api/`** - API reference (auto-generated from docstrings)
- **`ADR/`** - Architecture Decision Records
- **`archive/`** - Historical planning documents

## Configuration

See `mkdocs.yml` in the project root for MkDocs configuration.

## Contributing

When adding new documentation:

1. Add the file to `docs/`
2. Update the `nav` section in `mkdocs.yml`
3. Use Google-style docstrings in Python code for API docs
4. Test locally with `mkdocs serve`

## Research

See [RESEARCH_SPHINX_VS_MKDOCS.md](RESEARCH_SPHINX_VS_MKDOCS.md) for the decision rationale behind choosing MkDocs over Sphinx.
