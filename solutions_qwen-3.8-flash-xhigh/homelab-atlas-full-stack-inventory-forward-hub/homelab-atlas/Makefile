SHELL := /bin/bash
PY := .venv/bin/python
LIB := .data
DEMO_ENV := HUB_ADMIN_PASSWORD=atlas-demo HUB_SESSION_SECRET=atlas-demo-session-secret-change-me

.PHONY: setup install deps web-install web-build typecheck migrate seed demo serve reset doctor docker-build docker-up clean

setup: deps web-install

.venv:
	python3 -m venv .venv

.venv/.atlas-installed: pyproject.toml
	@test -d .venv || python3 -m venv .venv
	$(PY) -m pip install --upgrade pip >/dev/null
	$(PY) -m pip install -e .
	@touch .venv/.atlas-installed

deps: .venv/.atlas-installed

web-install: src/web/package.json
	@cd src/web && npm install --no-audit --no-fund

web-build: web-install
	@cd src/web && npm run build

typecheck: web-install
	@cd src/web && npx tsc --noEmit

migrate: deps
	@$(PY) -m homelab_atlas migrate --library-root $(LIB)

seed: deps
	@$(PY) -m homelab_atlas seed --library-root $(LIB)

demo: deps web-build
	@$(PY) -m homelab_atlas migrate --library-root $(LIB)
	@$(PY) -m homelab_atlas seed --library-root $(LIB)
	@echo ""
	@echo "  Homelab Atlas  ->  http://127.0.0.1:$${HUB_PORT:-8742}"
	@echo "  Login          ->  admin / atlas-demo"
	@echo ""
	@$(DEMO_ENV) $(PY) -m homelab_atlas serve --library-root $(LIB)

serve: deps
	@$(DEMO_ENV) $(PY) -m homelab_atlas serve --library-root $(LIB)

reset:
	@rm -rf $(LIB)
	@echo "Runtime data removed ($(LIB))."

doctor: deps
	@$(DEMO_ENV) $(PY) -m homelab_atlas doctor --library-root $(LIB) --web-dist src/web/dist

docker-build:
	docker build -t homelab-atlas .

docker-up:
	docker compose up --build

clean:
	rm -rf .venv src/web/node_modules src/web/dist $(LIB)
