PY ?= python3

.PHONY: test mutants verify

test:
	$(PY) -m unittest discover -s tests -v
	$(PY) tools/spec_trace.py SPEC.md tests

mutants:
	$(PY) mutants.py

verify:
	$(PY) verify.py
