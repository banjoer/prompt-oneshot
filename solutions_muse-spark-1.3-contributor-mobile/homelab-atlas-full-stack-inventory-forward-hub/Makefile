SHELL := /bin/bash
ROOT := $(CURDIR)
PY := $(ROOT)/.venv/bin/python
PIP := $(ROOT)/.venv/bin/pip
NPM := npm

# Layered settings: values here are only the demo defaults. The CLI itself
# still refuses to start when HUB_ADMIN_PASSWORD / HUB_SESSION_SECRET are
# absent, and every value can be overridden from the environment or a flag.
-include .env

DEMO_PASSWORD ?= atlas-demo
DEMO_SECRET ?= atlas-demo-session-secret-6f0f0d5a
DEMO_LIBRARY ?= $(or $(HUB_LIBRARY_ROOT),$(ROOT)/.data)

export HUB_ADMIN_PASSWORD HUB_SESSION_SECRET HUB_VPS_HOST HUB_SSH_USER
export HUB_LIBRARY_ROOT HUB_HOST HUB_PORT HUB_WEB_DIST

.PHONY: help setup migrate seed web-build typecheck demo serve reset doctor check-env

help:
	@echo "Homelab Atlas"
	@echo "  make setup      install Python + SPA dependencies"
	@echo "  make demo       migrate, seed-if-empty, build SPA, serve"
	@echo "  make serve      serve the existing library (no reseed)"
	@echo "  make reset      delete runtime data (./.data)"
	@echo "  make web-build  build the SPA"
	@echo "  make typecheck  typecheck the SPA"
	@echo "  make doctor     run environment diagnostics"

setup:
	python3 -m venv .venv
	$(PIP) install --upgrade pip >/dev/null
	$(PIP) install -e .
	cd src/web && $(NPM) install --no-audit --no-fund

ensure-env:
	@if [ ! -f .env ]; then \
		printf 'HUB_ADMIN_PASSWORD=%s\nHUB_SESSION_SECRET=%s\nHUB_LIBRARY_ROOT=%s\nHUB_VPS_HOST=vps.local\nHUB_SSH_USER=pedro\n' \
			'$(DEMO_PASSWORD)' '$(DEMO_SECRET)' '$(DEMO_LIBRARY)' > .env; \
		chmod 600 .env; \
		echo "wrote .env (demo credentials)"; \
	fi

migrate: ensure-env
	HUB_ADMIN_PASSWORD=$(DEMO_PASSWORD) HUB_SESSION_SECRET=$(DEMO_SECRET) HUB_LIBRARY_ROOT=$(DEMO_LIBRARY) \
		$(PY) -m homelab_atlas migrate --library-root $(DEMO_LIBRARY)

seed: ensure-env
	HUB_ADMIN_PASSWORD=$(DEMO_PASSWORD) HUB_SESSION_SECRET=$(DEMO_SECRET) HUB_LIBRARY_ROOT=$(DEMO_LIBRARY) \
		$(PY) -m homelab_atlas seed --library-root $(DEMO_LIBRARY)

web-build:
	cd src/web && $(NPM) run build

typecheck:
	cd src/web && $(NPM) run typecheck

demo: ensure-env
	@echo "Homelab Atlas — preparing demo"
	@HUB_LIBRARY_ROOT=$(DEMO_LIBRARY) HUB_ADMIN_PASSWORD=$(DEMO_PASSWORD) HUB_SESSION_SECRET=$(DEMO_SECRET) \
		$(PY) -m homelab_atlas migrate
	@HUB_LIBRARY_ROOT=$(DEMO_LIBRARY) HUB_ADMIN_PASSWORD=$(DEMO_PASSWORD) HUB_SESSION_SECRET=$(DEMO_SECRET) \
		$(PY) -m homelab_atlas seed
	@cd src/web && $(NPM) run build
	@echo ""
	@echo "──────────────────────────────────────────────"
	@echo "  Homelab Atlas is starting"
	@echo "  URL:      http://$(if $(HUB_HOST),$(HUB_HOST),127.0.0.1):$(if $(HUB_PORT),$(HUB_PORT),8742)"
	@echo "  Login:    admin"
	@echo "  Password: $(DEMO_PASSWORD)"
	@echo "  Library:  $(DEMO_LIBRARY)"
	@echo "──────────────────────────────────────────────"
	@echo ""
	@HUB_LIBRARY_ROOT=$(DEMO_LIBRARY) HUB_ADMIN_PASSWORD=$(DEMO_PASSWORD) HUB_SESSION_SECRET=$(DEMO_SECRET) \
		$(PY) -m homelab_atlas serve

serve: ensure-env
	HUB_LIBRARY_ROOT=$(DEMO_LIBRARY) \
		HUB_ADMIN_PASSWORD=$(or $(HUB_ADMIN_PASSWORD),$(DEMO_PASSWORD)) \
		HUB_SESSION_SECRET=$(or $(HUB_SESSION_SECRET),$(DEMO_SECRET)) \
		$(PY) -m homelab_atlas serve

reset:
	HUB_LIBRARY_ROOT=$(DEMO_LIBRARY) $(PY) -m homelab_atlas reset

doctor: ensure-env
	HUB_LIBRARY_ROOT=$(DEMO_LIBRARY) HUB_ADMIN_PASSWORD=$(DEMO_PASSWORD) HUB_SESSION_SECRET=$(DEMO_SECRET) \
		$(PY) -m homelab_atlas doctor
