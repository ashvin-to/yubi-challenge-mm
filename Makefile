run:
	docker build -t yubi-mm . && docker run --rm yubi-mm
test:
	PYTHONPATH=src:. python -m pytest -q
bench:
	PYTHONPATH=src python -m mm.bench > BENCH.md
