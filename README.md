# Barber

A subscription platform for independent barbershops, starting in Berlin. Each Shop gets a hosted Site and, optionally, a booking system.

Read [CLAUDE.md](CLAUDE.md), [GLOSSARY.md](GLOSSARY.md) and [docs/adr/](docs/adr/) before working.

## Getting started

You need Docker (with Compose), git and make.

```
docker compose up
```

Then open http://admin.localhost:8000/admin/ (the platform domain; browsers resolve
`*.localhost` to your machine). Any other host is a 404 until M4 seeds Shops.

If port 8000 is already taken on your machine, run `WEB_PORT=8001 docker compose up`
(or set `WEB_PORT` in `.env`) and use that port instead.

Create an Operator login (a member of our team who uses the internal admin):

```
make manage cmd="createsuperuser"
```

## Checks

```
make check   # format check, lint, then tests (against the compose Postgres)
make fmt     # auto-format and fix lint
```

Other targets: `up`, `down`, `build`, `migrate`, `shell`, `manage cmd="..."`.

## Settings and environment

- Settings: `config/settings/` (`base`, `dev`, `prod`, `test`).
- Environment variables are documented in `.env.example`. Dev defaults live in `docker-compose.yml`; copy `.env.example` to `.env` (or export a variable in your shell) to override them.
- Prod requires `SECRET_KEY` and `DATABASE_URL`.

## Shops on local domains

TODO (M4): how to reach a Shop's Site locally.
