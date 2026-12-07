all: help

.PHONY: help
help:
	@echo "Available targets:"
	@echo "- package: build python package"
	@echo "- test: run lint, typecheck, unit tests, integration tests, and package build"
	@echo "- test-lint: ruff format --check and ruff check"
	@echo "- test-typecheck: run pyright"
	@echo "- test-unit: run unit tests"
	@echo "- test-int: run integration tests"
	@echo "- format: ruff format and ruff check --fix"
	@echo "- codegen: regenerate OSC/OKS clients (ruff format + check --fix on generated/)"
	@echo "- osc-api-update: update to last osc-api version"
	@echo "- clean: clean temp files, venv, etc"

.PHONY: test
test: clean test-lint test-typecheck test-unit test-int package
	@echo "All tests: OK"

.PHONY: codegen
codegen:
	@uv run python -m osc_sdk_python.codegen.generator oks osc --skip-overlay

.PHONY: test-lint
test-lint:
	@uv run ruff format --check
	@uv run ruff check

.PHONY: test-typecheck
test-typecheck:
	@uv run pyright osc_sdk_python

.PHONY: test-unit
test-unit:
	@uv run pytest tests/unit

.PHONY: test-int
test-int:
	@uv run pytest -s tests/integration

.PHONY: format
format:
	@uv run ruff format
	@uv run ruff check --fix

.PHONY: package
package:
	@uv build

.PHONY: upload-package
upload-package: package
	@uv publish --trusted-publishing=always

.PHONY: clean
clean:
	@echo cleaning...
	rm -rf .venv osc_sdk_python.egg-info dist