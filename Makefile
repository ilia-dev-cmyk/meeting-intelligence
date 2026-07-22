.PHONY: up down logs build migrate admin test lint coverage shell

up:
	cp -n .env.example .env || true
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f backend celery-worker

build:
	docker compose build

migrate:
	docker compose exec backend alembic upgrade head

admin:
	docker compose exec backend python -m scripts.create_admin --email $(email) --password $(password) --name "$(name)"

test:
	cd backend && python -m pytest --cov=app --cov-report=term-missing

lint:
	cd backend && ruff check app tests

coverage:
	cd backend && python -m pytest --cov=app --cov-report=html && open htmlcov/index.html

shell:
	docker compose exec backend python
