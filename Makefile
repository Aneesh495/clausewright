SHELL := /bin/bash
SOURCE := $(shell git rev-parse HEAD 2>/dev/null)
export UV_CACHE_DIR ?= $(CURDIR)/.uv-cache

.PHONY: bootstrap demo test acceptance verify release serve
bootstrap:
	uv sync --locked

demo:
	uv run --locked clausewright demo build/demo

test:
	uv run --locked python -m unittest discover -s tests -v

acceptance:
	uv run --locked clausewright acceptance build/evidence --source "$(SOURCE)"

verify:
	uv run --locked clausewright verify build/evidence --source "$(SOURCE)"

release:
	bash tools/release.sh "$(SOURCE)" dist

serve:
	uv run --locked clausewright serve --vault build/vault.sqlite
