MAC_PYTHON := /Library/Frameworks/Python.framework/Versions/3.12/bin/python3
ifeq ($(wildcard $(MAC_PYTHON)),)
PYTHON ?= python3
else
PYTHON ?= $(MAC_PYTHON)
endif
FW ?= /Library/Frameworks/Python.framework/Versions/3.12/lib/python3.12/site-packages/src
PACKAGES := mybootstrap_core_itskovichanton mybootstrap_ioc_itskovichanton mybootstrap_mvc_itskovichanton mybootstrap_mvc_fastapi_itskovichanton mybootstrap_pyauth_itskovichanton

.PHONY: help config framework sdk-wheel images up down logs ps dev dev-stop dev-db web test test-unit test-integration test-ui

help:
	@echo "make config             write local config.yml files (localhost, demo password allgreen)"
	@echo "make dev                infra in Docker; serviceapi, adminapi, alerts, and Nuxt on this machine"
	@echo "make dev-stop           stop that dev stack; database volumes stay"
	@echo "make dev-db             start Postgres, Redis, RabbitMQ, and GlitchTip"
	@echo "make web                Nuxt dev server on :3000"
	@echo "make images             build Docker images (needs the framework checkout and ../allgreen-sdk)"
	@echo "make up                 build and start the full stack"
	@echo "make down               stop the stack"
	@echo "make logs               follow stack logs"
	@echo "make test-unit          unit tests, no network"
	@echo "make test-integration   API tests against the running stack"
	@echo "make test-ui            Selenium tests in Chrome"
	@echo "make test               all three"

config:
	set -a; [ -f .env ] && . ./.env; set +a; \
	PGHOST=localhost PGPORT=15432 REDIS_HOST=localhost REDIS_PORT=6380 \
	ADMINAPI_URL=http://127.0.0.1:8082 \
	SERVICEAPI_URL=http://127.0.0.1:8081 \
	ALERTS_URL=http://127.0.0.1:8084 \
	S3_ENDPOINT=$${S3_ENDPOINT:-http://127.0.0.1:9000} \
	S3_ACCESS_KEY=$${S3_ACCESS_KEY:-allgreen} \
	S3_SECRET_KEY=$${S3_SECRET_KEY:-$${ALLGREEN_PASSWORD:-allgreen}} \
	PGPASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	SERVICEAPI_AUTH_PASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	ADMINAPI_AUTH_PASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	AGENT_PASSWORD=$${AGENT_PASSWORD:-$${ALLGREEN_PASSWORD:-allgreen}} \
	RABBIT_HOST=localhost RABBIT_PORT=5672 \
	RABBIT_USER=$${RABBIT_USER:-allgreen} \
	RABBIT_PASSWORD=$${RABBIT_PASSWORD:-$${ALLGREEN_PASSWORD:-allgreen}} \
	$(PYTHON) deploy/render_config.py serviceapi serviceapi/config.yml && \
	PGHOST=localhost PGPORT=15432 REDIS_HOST=localhost REDIS_PORT=6380 \
	ADMINAPI_URL=http://127.0.0.1:8082 \
	SERVICEAPI_URL=http://127.0.0.1:8081 \
	ALERTS_URL=http://127.0.0.1:8084 \
	S3_ENDPOINT=$${S3_ENDPOINT:-http://127.0.0.1:9000} \
	S3_ACCESS_KEY=$${S3_ACCESS_KEY:-allgreen} \
	S3_SECRET_KEY=$${S3_SECRET_KEY:-$${ALLGREEN_PASSWORD:-allgreen}} \
	PGPASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	SERVICEAPI_AUTH_PASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	ADMINAPI_AUTH_PASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	RABBIT_HOST=localhost RABBIT_PORT=5672 \
	RABBIT_USER=$${RABBIT_USER:-allgreen} \
	RABBIT_PASSWORD=$${RABBIT_PASSWORD:-$${ALLGREEN_PASSWORD:-allgreen}} \
	$(PYTHON) deploy/render_config.py adminapi adminapi/config.yml && \
	PGHOST=localhost PGPORT=15432 REDIS_HOST=localhost REDIS_PORT=6380 \
	ADMINAPI_URL=http://127.0.0.1:8082 \
	SERVICEAPI_URL=http://127.0.0.1:8081 \
	PGPASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	SERVICEAPI_AUTH_PASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	ADMINAPI_AUTH_PASSWORD=$${ALLGREEN_PASSWORD:-allgreen} \
	RABBIT_HOST=localhost RABBIT_PORT=5672 \
	RABBIT_USER=$${RABBIT_USER:-allgreen} \
	RABBIT_PASSWORD=$${RABBIT_PASSWORD:-$${ALLGREEN_PASSWORD:-allgreen}} \
	$(PYTHON) deploy/render_config.py alerts alerts/config.yml

framework:
	rm -rf .build/framework
	mkdir -p .build/framework/src .build/docker-cli
	@for pkg in $(PACKAGES); do \
		rsync -a --exclude __pycache__ --exclude .idea --exclude '*.pyc' "$(FW)/$$pkg" .build/framework/src/; \
	done
	@set -e; \
	for darch in aarch64 x86_64; do \
		mkdir -p ".build/docker-cli/$$darch"; \
		if [ ! -x ".build/docker-cli/$$darch/docker" ]; then \
			curl -fsSL "https://download.docker.com/linux/static/stable/$$darch/docker-27.5.1.tgz" | tar -xz -C /tmp docker/docker; \
			mv /tmp/docker/docker ".build/docker-cli/$$darch/docker"; \
			chmod +x ".build/docker-cli/$$darch/docker"; \
		fi; \
		if [ ! -x ".build/docker-cli/$$darch/docker-compose" ]; then \
			curl -fsSL "https://github.com/docker/compose/releases/download/v2.32.4/docker-compose-linux-$$darch" \
				-o ".build/docker-cli/$$darch/docker-compose"; \
			chmod +x ".build/docker-cli/$$darch/docker-compose"; \
		fi; \
	done

SDK ?= ../allgreen-sdk

images: framework sdk-wheel
	docker compose -f docker-compose.yml -f docker-compose.build.yml build

sdk-wheel:
	@test -f "$(SDK)/pyproject.toml" || { echo "SDK checkout is missing: $(SDK)"; exit 1; }
	rm -rf .build/allgreen-sdk
	mkdir -p .build/allgreen-sdk
	$(PYTHON) -m build --wheel --outdir .build/allgreen-sdk "$(SDK)"

up: images
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

dev:
	SDK="$(SDK)" PYTHON="$(PYTHON)" bash deploy/dev.sh

dev-stop:
	bash deploy/dev-stop.sh

dev-db:
	bash deploy/ensure-dev-env.sh
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres redis migrate glitchtip-db glitchtip rabbitmq

web:
	bash deploy/dev-ui.sh

test-unit:
	$(PYTHON) -m pytest tests/unit -m unit

test-integration:
	$(PYTHON) -m pytest tests/integration -m integration

test-ui:
	$(PYTHON) -m pytest tests/ui -m ui

test: test-unit test-integration test-ui
