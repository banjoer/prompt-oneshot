SHELL := /bin/sh
PY := .venv/bin/python
PIP := .venv/bin/pip
# Override the runtime directory with LIB=/path or HUB_LIBRARY_ROOT=/path.
LIB ?= .data
export HUB_LIBRARY_ROOT ?= $(LIB)
export HUB_ADMIN_PASSWORD ?= atlas-demo
export HUB_SESSION_SECRET ?= atlas-demo-session-secret-please-change
export HUB_VPS_HOST ?= vps.local
export HUB_SSH_USER ?= pedro

.PHONY: setup demo serve reset web-build typecheck migrate seed doctor clean

setup:
	@test -d .venv || python3 -m venv .venv
	@$(PIP) install -q --upgrade pip
	@$(PIP) install -q -e .
	@cd src/web && npm install --no-audit --no-fund

demo: web-build
	@mkdir -p $(HUB_LIBRARY_ROOT)
	@$(PY) -m homelab_atlas migrate
	@$(PY) -m homelab_atlas seed
	@echo ""
	@echo "  Homelab Atlas"
	@echo "  URL:   http://127.0.0.1:8742"
	@echo "  Login: admin / $${HUB_ADMIN_PASSWORD}"
	@echo ""
	@$(PY) -m homelab_atlas serve

serve:
	@$(PY) -m homelab_atlas migrate
	@echo "  Homelab Atlas → http://127.0.0.1:8742  (login: admin)"
	@$(PY) -m homelab_atlas serve

migrate:
	@$(PY) -m homelab_atlas migrate

seed:
	@$(PY) -m homelab_atlas seed

doctor:
	@$(PY) -m homelab_atlas doctor

reset:
	@rm -rf $(HUB_LIBRARY_ROOT)
	@echo "removed $(HUB_LIBRARY_ROOT)"

web-build:
	@cd src/web && npm run build

typecheck:
	@cd src/web && npm run typecheck

clean:
	@rm -rf .venv src/web/node_modules src/web/dist
