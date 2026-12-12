.PHONY: setup run test bench ingest
PY ?= python3   # e.g. make setup PY=python3.12
setup:  ## create venv + install
	$(PY) -m venv .venv && .venv/bin/pip install -r requirements.txt
run:    ## start the server on http://localhost:8000 (loads the CSV on first start)
	.venv/bin/uvicorn app.main:app --port 8000
ingest: ## load a CSV by hand (safe to run twice)
	.venv/bin/python -m app.ingest data/sample_meter_data.csv
test:
	.venv/bin/python -m pytest -q
bench:
	.venv/bin/python scripts/bench.py
