SHELL := /bin/sh

VENV := .venv
PYTHON := $(VENV)/bin/python
ATLAS := $(VENV)/bin/homelab-atlas
LIBRARY_ROOT ?= .data
PORT ?= 8742

# Demo credentials (override in the environment for anything real).
HUB_ADMIN_PASSWORD ?= atlas-demo
HUB_SESSION_SECRET ?= atlas-demo-session-secret-change-me
HUB_VPS_HOST ?= vps.local
HUB_SSH_USER ?= pedro

export HUB_ADMIN_PASSWORD
export HUB_SESSION_SECRET
export HUB_VPS_HOST
export HUB_SSH_USER

.PHONY: setup demo serve migrate seed reset web-build web-install typecheck doctor clean docker-up

setup:
	python3 -m venv $(VENV)
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e .
	cd src/web && npm install

demo:
	@echo "Homelab Atlas demo"
	$(ATLAS) --library-root $(LIBRARY_ROOT) migrate
	$(ATLAS) --library-root $(LIBRARY_ROOT) seed
	$(MAKE) web-build
	@echo ""
	@echo "  URL:      http://127.0.0.1:$(PORT)"
	@echo "  Login:    admin / $(HUB_ADMIN_PASSWORD)"
	@echo "  Data:     $(LIBRARY_ROOT)"
	@echo ""
	$(ATLAS) --library-root $(LIBRARY_ROOT) --port $(PORT) serve

serve:
	$(ATLAS) --library-root $(LIBRARY_ROOT) --port $(PORT) serve

migrate:
	$(ATLAS) --library-root $(LIBRARY_ROOT) migrate

seed:
	$(ATLAS) --library-root $(LIBRARY_ROOT) seed

reset:
	$(ATLAS) --library-root $(LIBRARY_ROOT) reset

web-install:
	cd src/web && npm install

web-build:
	cd src/web && npm run build

typecheck:
	cd src/web && npm run typecheck

doctor:
	$(ATLAS) --library-root $(LIBRARY_ROOT) --port $(PORT) doctor

docker-up:
	docker compose up --build

clean:
	rm -rf $(VENV) src/web/node_modules src/web/dist
