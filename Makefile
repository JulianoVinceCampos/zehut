# zehut: atalhos de desenvolvimento. `make` sozinho lista os alvos.
# Com Docker:  make up    (sobe em http://localhost:8080 e roda o smoke)
# Sem Docker:  make install && make serve

SHELL := /bin/bash
VENV ?= .venv
PY := $(VENV)/bin/python
PORT ?= 8080
URL ?= http://127.0.0.1:$(PORT)
COMPOSE ?= docker compose

.DEFAULT_GOAL := help
.PHONY: help install serve check test lint fmt typecheck audit ci up down logs reset smoke clean

help: ## lista os alvos
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

$(PY):
	python3 -m venv $(VENV)
	$(PY) -m pip install -q --upgrade pip

install: $(PY) ## cria .venv com dependencias de desenvolvimento
	$(PY) -m pip install -q -r requirements-dev.txt
	$(PY) -m pip install -q --no-deps -e .

serve: ## sobe API + console sem Docker (dados em .data/)
	ZEHUT_DATA_DIR=.data PORT=$(PORT) $(PY) -m zehut serve

check: ## valida docker/seed e docker/policies sem subir nada
	ZEHUT_DATA_DIR=.data $(PY) -m zehut check

test: ## testes com cobertura (minimo 80%)
	$(PY) -m pytest

lint: ## ruff (regras e formato)
	$(PY) -m ruff check src tests scripts
	$(PY) -m ruff format --check src tests scripts

fmt: ## formata o codigo
	$(PY) -m ruff check --fix src tests scripts
	$(PY) -m ruff format src tests scripts

typecheck: ## mypy estrito
	$(PY) -m mypy

audit: ## vulnerabilidades conhecidas nas dependencias fixadas
	$(PY) -m pip install -q pip-audit
	$(PY) -m pip_audit -r requirements.txt --strict

ci: lint typecheck test check ## o mesmo que o CI roda antes da imagem

up: ## docker compose: build, sobe e roda o smoke
	$(COMPOSE) up --build -d
	python3 scripts/smoke.py $(URL)
	@echo "zehut no ar em $(URL)"

down: ## para o compose (mantem o volume de dados)
	$(COMPOSE) down

logs: ## acompanha os logs do container
	$(COMPOSE) logs -f zehut

reset: ## recarrega a configuracao de docker/ e apaga o que foi feito na demo
	$(COMPOSE) exec zehut zehut seed --reset
	$(COMPOSE) restart zehut

smoke: ## teste de ponta a ponta contra $(URL)
	python3 scripts/smoke.py $(URL)

clean: ## apaga caches e dados locais (nao mexe no volume do Docker)
	rm -rf .data .pytest_cache .mypy_cache .ruff_cache .coverage coverage.xml htmlcov build dist src/*.egg-info
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
