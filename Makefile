.PHONY: install install-dev test lint format typecheck prove clean

install:
	python -m pip install -e .

install-dev:
	python -m pip install -e ".[dev]"

test:
	python -m pytest tests/

lint:
	python -m ruff check .
	python -m ruff format --check .

format:
	python -m ruff format .
	python -m ruff check --fix .

typecheck:
	python -m mypy src/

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
