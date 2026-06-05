.PHONY: help install dev-install migrate upgrade seed test test-unit test-integration \
        lint format typecheck docker-up docker-down docker-logs \
        run-worker run-beat hunt preview init-db

help:
	@echo "Machine à Lead — commandes disponibles :"
	@echo ""
	@echo "  Installation (pip) :"
	@echo "    install          pip install -e ."
	@echo "    dev-install      pip install -e \".[dev]\""
	@echo ""
	@echo "  Pipeline :"
	@echo "    hunt             python main.py hunt"
	@echo "    preview          python main.py hunt --preview"
	@echo "    init-db          python main.py init --seed"
	@echo ""
	@echo "  Base de données :"
	@echo "    seed             python scripts/seed_sources.py"
	@echo "    migrate          alembic revision --autogenerate -m \"$(MSG)\""
	@echo "    upgrade          alembic upgrade head"
	@echo ""
	@echo "  Tests :"
	@echo "    test             pytest tests/ -v"
	@echo "    test-unit        pytest tests/unit/ -v"
	@echo "    test-integration pytest tests/integration/ -v"
	@echo "    test-source      python scripts/test_source.py $(SOURCE)"
	@echo ""
	@echo "  Qualité :"
	@echo "    lint             ruff check ."
	@echo "    format           ruff format ."
	@echo "    typecheck        mypy . --ignore-missing-imports"
	@echo ""
	@echo "  Docker (optionnel) :"
	@echo "    docker-up        PostgreSQL + Redis"
	@echo "    docker-down      Arrêter les services"
	@echo "    docker-logs      Logs en direct"
	@echo ""
	@echo "  Celery (optionnel) :"
	@echo "    run-worker       Worker Celery"
	@echo "    run-beat         Planificateur Celery Beat"

install:
	pip install -e .

dev-install:
	pip install -e ".[dev]"

seed:
	python scripts/seed_sources.py

init-db:
	python main.py init --seed

hunt:
	python main.py hunt

preview:
	python main.py hunt --preview

migrate:
	alembic revision --autogenerate -m "$(MSG)"

upgrade:
	alembic upgrade head

test:
	pytest tests/ -v

test-unit:
	pytest tests/unit/ -v

test-integration:
	pytest tests/integration/ -v

test-source:
	python scripts/test_source.py $(SOURCE)

lint:
	ruff check .

format:
	ruff format .

typecheck:
	mypy . --ignore-missing-imports

docker-up:
	docker compose -f docker/docker-compose.yml up -d
	@echo "Services démarrés — PostgreSQL:5432, Redis:6379"

docker-down:
	docker compose -f docker/docker-compose.yml down

docker-logs:
	docker compose -f docker/docker-compose.yml logs -f

run-worker:
	celery -A tasks.celery_app worker --loglevel=info --concurrency=4

run-beat:
	celery -A tasks.celery_app beat --loglevel=info --scheduler celery.beat:PersistentScheduler
