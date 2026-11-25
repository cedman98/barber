# Run one-off containers as the host user so files they create (e.g. migrations) are yours.
RUN = docker compose run --rm --user "$$(id -u):$$(id -g)" web

.PHONY: up down build migrate shell manage fmt lint test check seed messages

up:
	docker compose up

down:
	docker compose down

build:
	docker compose build

migrate:
	$(RUN) python manage.py migrate

shell:
	$(RUN) python manage.py shell

manage:
	$(RUN) python manage.py $(cmd)

fmt:
	$(RUN) sh -c "ruff format . && ruff check --fix ."

lint:
	$(RUN) sh -c "ruff format --check . && ruff check ."

test:
	$(RUN) pytest

check: lint test

seed:
	$(RUN) python manage.py seed_demo

messages:
	$(RUN) sh -c "python manage.py makemessages -l de --ignore '.venv/*' --ignore 'node_modules/*' --no-location && python manage.py compilemessages --ignore '.venv/*' --ignore 'node_modules/*'"
