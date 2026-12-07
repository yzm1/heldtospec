.PHONY: install install-dev test lint format typecheck boundary derived check prove clean

# Each target runs what the matching CI job runs (.github/workflows/ci.yml),
# so a green `make check` predicts a green Lint, Type Check, API Boundary and
# Test job.

install:
	python -m pip install -e .

install-dev:
	python -m pip install -e ".[dev]"
	python -m pip install -e packages/heldtospec-llm -e packages/heldtospec-ml -e packages/heldtospec-stats
	python -m pip install -r requirements/quality-tools.txt

test:
	python -m pytest tests/ -W error -n auto --dist loadfile
	python -m pytest packages/*/tests -W error -q

# The readiness step takes --allow-dirty: CI runs it on a clean checkout, and
# locally the tree is usually mid-change, which is not what it is checking.
lint:
	python -m ruff check .
	python -m ruff format --check .
	python -m bandit -c pyproject.toml -r src/ packages/*/src -q
	python tools/check_maintainability.py
	python tools/verify_release_readiness.py --allow-dirty

format:
	python -m ruff format .
	python -m ruff check --fix .

typecheck:
	python -m mypy src/ packages/*/src/

# CI verifies the committed snapshot (--source head); locally the working tree.
# For an intended contract change: python -m boundver generate --source working-tree
boundary:
	python -m boundver validate-config
	python -m boundver verify --source working-tree --transitive
	python -m boundver coverage --source working-tree --strict --summary

# Regenerate the derived artifacts and record Boundver receipts for them. Run
# after changing the config model, the CLI parser or a generator; then review
# and relock with `python -m boundver generate --source working-tree`.
derived:
	python scripts/generate_config_schema.py
	python scripts/generate_cli_reference.py
	heldtospec --show-completion --completion-shell bash > completions/heldtospec.bash
	heldtospec --show-completion --completion-shell zsh > completions/_heldtospec
	heldtospec --show-completion --completion-shell fish > completions/heldtospec.fish
	python -m boundver record-derivation config-schema --source working-tree
	python -m boundver record-derivation cli-reference --source working-tree
	python -m boundver record-derivation shell-completions --source working-tree

check: lint typecheck boundary test

# Regenerate the soundness register for the worked contract. The gate that
# holds it -- `tests/contracts/test_the_shipped_contract_stays_defended.py` --
# runs with the suite; this is how you update the baseline after an intended
# change, and the test's failure message says so.
prove:
	python -m heldtospec contract prove examples/contracts/orders.yaml \
		--register examples/contracts/orders.soundness.json \
		--reference customers=examples/contracts/customers.csv

clean:
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info
	find . -name "__pycache__" -type d -exec rm -rf {} +
	find . -name "*.pyc" -delete
