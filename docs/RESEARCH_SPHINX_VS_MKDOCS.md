# API Documentation Tool Research: Sphinx vs MkDocs

**Task**: 21.1.1  
**Date**: 2026-01-10  
**Researcher**: A3  
**Decision**: Recommend **MkDocs with mkdocstrings**

---

## Executive Summary

For Quivra's API documentation needs, **MkDocs with the mkdocstrings plugin** is recommended over Sphinx because:
1. **Simpler setup** - Markdown-first, easier to maintain
2. **Modern UI** - Material theme out of the box, better mobile support
3. **Faster builds** - Significantly faster than Sphinx for small-to-medium projects
4. **Lower barrier** - Contributors familiar with Markdown can edit docs easily
5. **GitHub Pages integration** - One-command deployment

Sphinx remains superior for large-scale projects (like NumPy, Django) but is overkill for Quivra's current scope.

---

## Comparison Matrix

| Criterion | Sphinx | MkDocs + mkdocstrings | Winner |
|-----------|--------|----------------------|--------|
| **Setup Complexity** | High (RST, conf.py) | Low (YAML, Markdown) | MkDocs |
| **Learning Curve** | Steep | Gentle | MkDocs |
| **Build Speed** | Slow (>10s for small projects) | Fast (<2s) | MkDocs |
| **Theme Quality** | Good (RTD, Book) | Excellent (Material) | MkDocs |
| **Python API Docs** | Excellent (autodoc) | Excellent (mkdocstrings) | Tie |
| **Search** | Robust | Good (lunr.js) | Sphinx |
| **Extensibility** | Very high | Moderate | Sphinx |
| **PDF Export** | Built-in (LaTeX) | Plugin required | Sphinx |
| **Math Support** | Excellent (MathJax) | Good (MathJax via plugin) | Sphinx |
| **Maintenance** | High effort | Low effort | MkDocs |
| **GitHub Pages** | Manual setup | One command (`mkdocs gh-deploy`) | MkDocs |
| **Community Size** | Very large | Large and growing | Sphinx |
| **Version Dropdown** | Built-in (sphinx-multiversion) | Plugin (mike) | Sphinx |
| **API Stability** | Very stable | Stable | Tie |

---

## Detailed Analysis

### Sphinx

**Strengths**:
- Industry standard for Python projects (NumPy, Django, Flask, Requests)
- Extremely powerful for complex documentation (cross-references, domain-specific markup)
- Built-in support for versioning, internationalization, PDF generation
- Rich ecosystem of extensions (napoleon, autodoc, intersphinx, sphinx-gallery)
- Excellent for projects with both narrative docs and extensive API reference

**Weaknesses**:
- ReStructuredText (RST) is less familiar than Markdown
- Configuration is verbose (`conf.py` can become complex)
- Slower build times (matters for continuous deployment)
- Higher barrier to entry for non-technical contributors
- Themes often look dated without customization

**Best For**:
- Large projects with extensive API surface (100+ modules)
- Projects requiring LaTeX/PDF output
- Projects needing advanced cross-referencing (e.g., linking to CPython docs)
- Teams already invested in Sphinx ecosystem

### MkDocs with mkdocstrings

**Strengths**:
- Markdown-first (familiar to most developers)
- Material theme is beautiful and modern by default
- Fast builds (incremental rebuilds are instant)
- Simple YAML configuration
- `mkdocs serve` provides live-reload during development
- GitHub Pages deployment is trivial (`mkdocs gh-deploy`)
- mkdocstrings plugin generates API docs from docstrings (Google, NumPy, Sphinx style)
- Lower barrier to contribution (Markdown is universal)

**Weaknesses**:
- Less powerful for extremely complex documentation structures
- Plugin ecosystem smaller than Sphinx
- PDF generation requires external tools
- Version dropdown requires additional plugin (mike)
- Fewer advanced features (bibliography, advanced math, etc.)

**Best For**:
- Small-to-medium Python projects (<50 modules)
- Projects prioritizing ease of contribution and maintenance
- Modern, mobile-friendly documentation
- Fast iteration cycles (startups, open-source projects)
- GitHub Pages hosting

---

## Quivra-Specific Considerations

### Project Scale
- **Modules**: ~30-40 modules in `src/quivra/`
- **API Surface**: Moderate (not NumPy-scale)
- **Documentation Needs**: Mix of narrative (guides, tutorials) and API reference

**Verdict**: MkDocs is sufficient for current scale. Sphinx would add unnecessary complexity.

### Target Audience
- **Primary**: Data engineers and analysts (Python-literate but not necessarily Sphinx-literate)
- **Secondary**: Contributors (open-source)

**Verdict**: Markdown lowers barrier to contribution compared to RST.

### Existing Documentation
- Already using Markdown (README.md, FEATURES.md, etc.)
- No existing RST files

**Verdict**: MkDocs maintains consistency with existing format.

### Deployment
- GitHub Pages is the likely target
- CI/CD pipeline should be simple

**Verdict**: MkDocs' `mkdocs gh-deploy` is one command. Sphinx requires more setup.

### Team Familiarity
- No indication of Sphinx expertise
- Markdown is universal

**Verdict**: MkDocs reduces onboarding time.

### Future-Proofing
- If Quivra grows to Django-scale, migration to Sphinx is possible
- Many projects start with MkDocs and only migrate to Sphinx if needed

**Verdict**: Start with MkDocs, migrate if growth demands it.

---

## Real-World Examples

### Projects Using MkDocs
- **FastAPI**: One of the best-documented Python projects, uses MkDocs Material
- **Typer**: CLI framework by FastAPI author, uses MkDocs
- **Pydantic**: Uses MkDocs Material for excellent API docs
- **httpx**: Modern HTTP client, uses MkDocs
- **Poetry**: Python dependency manager, uses MkDocs

### Projects Using Sphinx
- **NumPy/SciPy/Pandas**: Scientific computing stack
- **Django**: Web framework (massive API surface)
- **Flask**: Web framework
- **Requests**: HTTP library (historical reasons)

**Observation**: Modern Python projects increasingly choose MkDocs for its simplicity and modern UX.

---

## Implementation Recommendation

### Proposed Stack
1. **MkDocs** (core tool)
2. **Material for MkDocs** (theme - best-in-class)
3. **mkdocstrings** (API doc generation from docstrings)
4. **pymdown-extensions** (enhanced Markdown features)

### Configuration Example

```yaml
# mkdocs.yml
site_name: Quivra Documentation
site_description: Declarative data quality validation with Polars
site_url: https://quivra.readthedocs.io/

repo_name: yzm1/quivra
repo_url: https://github.com/yzm1/quivra

theme:
  name: material
  palette:
    - scheme: default
      primary: indigo
      accent: indigo
  features:
    - navigation.tabs
    - navigation.sections
    - navigation.expand
    - search.suggest
    - search.highlight
    - content.code.copy

plugins:
  - search
  - mkdocstrings:
      handlers:
        python:
          paths: [src]
          options:
            docstring_style: google
            show_source: true
            show_root_heading: true

markdown_extensions:
  - pymdownx.highlight
  - pymdownx.superfences
  - pymdownx.tabbed
  - admonition
  - codehilite

nav:
  - Home: index.md
  - Getting Started: getting-started.md
  - User Guide:
    - Configuration: config-reference.md
    - Metrics: metrics.md
    - Custom Metrics: custom-metrics.md
  - API Reference:
    - Core: api/core.md
    - Config: api/config.md
    - Evaluator: api/evaluator.md
  - Development:
    - Contributing: contributing.md
    - Architecture: architecture.md
```

### Docstring Style

Use **Google style** docstrings (already common in Python, well-supported):

```python
def validate_data(df: pl.DataFrame, config: Config) -> ValidationResult:
    """Validate a DataFrame against a configuration.
    
    Args:
        df: The DataFrame to validate.
        config: The validation configuration.
    
    Returns:
        A ValidationResult containing pass/fail status and details.
    
    Raises:
        ConfigError: If the configuration is invalid.
        DataIngestError: If the DataFrame cannot be processed.
    
    Examples:
        >>> config = load_config("config.yaml")
        >>> result = validate_data(df, config)
        >>> assert result.passed
    """
```

### Deployment to GitHub Pages

```yaml
# .github/workflows/docs.yml
name: Deploy Documentation

on:
  push:
    branches: [main]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-python@v4
        with:
          python-version: '3.12'
      - run: pip install mkdocs-material mkdocstrings[python]
      - run: mkdocs gh-deploy --force
```

---

## Migration Path (If Needed)

If Quivra eventually outgrows MkDocs:
1. Convert Markdown to RST (automated tools exist: `m2r2`)
2. Migrate `mkdocs.yml` to Sphinx `conf.py`
3. Switch theme to Sphinx Book Theme or Furo
4. Minimal docstring changes (Google style works with Sphinx via napoleon extension)

**Estimated effort**: 2-4 hours for a project of Quivra's size.

---

## Decision

**Recommendation**: **Adopt MkDocs with Material theme and mkdocstrings**

**Rationale**:
1. Quivra is a small-to-medium Python project (not Django-scale)
2. Existing documentation is Markdown
3. Modern, mobile-friendly docs improve user experience
4. Lower barrier to contribution
5. Faster iteration (live reload, fast builds)
6. Easier GitHub Pages deployment

**Action Items** (if accepted):
- [ ] Task 21.1.2: Set up MkDocs configuration
- [ ] Task 21.1.3: Add Google-style docstrings to public API
- [ ] Task 21.1.4: Configure GitHub Actions for auto-deployment
- [ ] Task 21.1.5: Add usage examples to docstrings

---

## References

- [MkDocs Documentation](https://www.mkdocs.org/)
- [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/)
- [mkdocstrings](https://mkdocstrings.github.io/)
- [Sphinx Documentation](https://www.sphinx-doc.org/)
- [FastAPI Docs](https://fastapi.tiangolo.com/) (MkDocs example)
- [Real Python: Documenting Python Code](https://realpython.com/documenting-python-code/)
