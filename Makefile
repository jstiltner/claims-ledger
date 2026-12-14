PY ?= .venv/Scripts/python
ifeq ($(OS),)
PY = .venv/bin/python
endif

.PHONY: test lint verify dev heldout claims

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check . && $(PY) -m ruff format --check . && $(PY) -m mypy

verify:
	$(PY) tools/verify.py

dev:
	$(PY) -m sim.run --split dev --out results/dev/stage1_dev.json

heldout: verify
	$(PY) -m sim.run --split heldout --sweep --out results/stage1_heldout_$$(date +%F).json

claims:
	$(PY) tools/check_public_claims.py
