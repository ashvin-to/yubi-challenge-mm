run:
	docker build -t yubi-mm . && docker run --rm yubi-mm
run-rust:
	docker build -f Dockerfile.rust -t yubi-mm . && docker run --rm yubi-mm
test:
	PYTHONPATH=src:. python -m pytest -q
bench:
	PYTHONPATH=src python -m mm.bench > BENCH.md
