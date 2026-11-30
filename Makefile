PYTHON ?= /Library/Frameworks/Python.framework/Versions/3.12/bin/python3
FW ?= /Library/Frameworks/Python.framework/Versions/3.12/lib/python3.12/site-packages/src
PACKAGES := mybootstrap_core_itskovichanton mybootstrap_ioc_itskovichanton mybootstrap_mvc_itskovichanton mybootstrap_mvc_fastapi_itskovichanton mybootstrap_pyauth_itskovichanton

.PHONY: help config framework images up down logs ps dev-db web

help:
	@echo "make config    write local config.yml files (localhost, demo password allgreen)"
	@echo "make dev-db    start Postgres, Redis, and GlitchTip"
	@echo "make web       Nuxt dev server on :3000"
	@echo "make images    build Docker images (needs the local framework checkout)"
	@echo "make up        build and start the full stack"
	@echo "make down      stop the stack"
	@echo "make logs      follow stack logs"

config:
	PGHOST=localhost PGPASSWORD=allgreen $(PYTHON) deploy/render_config.py serviceapi serviceapi/config.yml
	PGHOST=localhost PGPASSWORD=allgreen $(PYTHON) deploy/render_config.py adminapi adminapi/config.yml
	PGHOST=localhost REDIS_HOST=localhost $(PYTHON) deploy/render_config.py alerts alerts/config.yml
	$(PYTHON) deploy/render_config.py adminui adminui/config.yml

framework:
	rm -rf .build/framework
	mkdir -p .build/framework/src
	@for pkg in $(PACKAGES); do \
		rsync -a --exclude __pycache__ --exclude .idea --exclude '*.pyc' "$(FW)/$$pkg" .build/framework/src/; \
	done

images: framework
	docker compose -f docker-compose.yml -f docker-compose.build.yml build

up: images
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

dev-db:
	docker compose up -d postgres redis migrate glitchtip-db glitchtip

web:
	cd web && npm install && npm run dev
