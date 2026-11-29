# mbulakui — общая Flet-библиотека
# Python: предпочтительно /Library/Frameworks/Python.framework/Versions/3.12/bin/python3

PYTHON ?= /Library/Frameworks/Python.framework/Versions/3.12/bin/python3
PIP    ?= /Library/Frameworks/Python.framework/Versions/3.12/bin/pip3

REPO_ROOT := $(shell pwd)

export PYTHONPATH := $(REPO_ROOT):/Library/Frameworks/Python.framework/Versions/3.12/lib/python3.12/site-packages

.PHONY: help install run lint

help:
	@echo "Цели:"
	@echo "  install  — зависимости"
	@echo "  run      — тестовое UI в браузере (http://127.0.0.1:8550)"
	@echo "  lint     — ruff"

install:
	$(PIP) install -r requirements.txt
	@echo "OK: зависимости установлены"

run:
	PYTHONUNBUFFERED=1 $(PYTHON) main.py

lint:
	$(PYTHON) -m ruff check src main.py
