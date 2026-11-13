# Python (FastAPI / Django / scripts)
tags: python, phython, fastapi, django, flask, pandas, automation script, data pipeline, scraping, celery
detect: pyproject.toml,requirements.txt,manage.py
tools: python3
scaffold: mkdir -p {name}/app {name}/tests && python3 -m venv {name}/.venv
verify: (test -f manage.py && python3 manage.py check && python3 manage.py test) || python3 -m pytest -q

## Structure
- FastAPI: app/main.py (create_app), app/api/<resource>.py (routers), app/schemas/ (Pydantic), app/models/ (SQLAlchemy 2.0), app/services/, app/core/config.py (pydantic-settings from env), alembic/ migrations, tests/.
- Django: project/settings split (base/dev/prod), apps per domain, migrations committed, DRF for APIs, admin for back office.

## Conventions
- Type hints everywhere; Pydantic models for input/output; never trust request data.
- Secrets from env (.env not committed); passwords via passlib/Django hashers.
- DB sessions per request (dependency) and transactions for multi-step writes; Alembic/Django migrations, never edit old ones.
- Background work: Celery/RQ/arq; scheduled jobs: APScheduler/celery beat; logging module, not print.
- Format/lint: ruff (+ ruff format); pin dependencies (requirements.txt or uv/poetry lock).

## Testing & verify
- pytest + httpx TestClient (FastAPI) or Django TestCase; factory fixtures; test auth + validation + main flows.

## Gotchas
- Blocking calls inside async endpoints → use async drivers or run_in_threadpool.
- Mutable default arguments; naive datetimes (use timezone-aware UTC).
- Django: N+1 → select_related/prefetch_related; DEBUG=False + ALLOWED_HOSTS in prod.
