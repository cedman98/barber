# Barber

A subscription platform for independent barbershops, starting in Berlin. Each Shop gets a hosted Site and, optionally, a booking system.

Read [CLAUDE.md](CLAUDE.md), [GLOSSARY.md](GLOSSARY.md) and [docs/adr/](docs/adr/) before working.

## Getting started

You need Docker (with Compose), git and make.

```
docker compose up
```

Then open http://admin.localhost:8000/admin/ (the platform domain; browsers resolve
`*.localhost` to your machine). Any other host is a 404 until you seed Shops (see below).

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

Other targets: `up`, `down`, `build`, `migrate`, `shell`, `seed`, `messages`, `manage cmd="..."`.

After adding or changing translatable text, run `make messages`. It updates `locale/de/LC_MESSAGES/django.po` and compiles the `.mo`. Fill in the new German `msgstr` entries, run it again, and commit both files.

## CI

The code is hosted in a GitHub repository. It is public for now, without a licence (all rights reserved), and becomes private again once we have GitHub Pro. [.github/workflows/check.yml](.github/workflows/check.yml) runs on every push and pull request. It builds the same `dev` image as local development and runs `make check` with the same Postgres 17 from `docker-compose.yml`. There is one definition of the gate, the Makefile, and CI calls it.

`master` is protected. Changes land only through a pull request whose `check` run has passed, and this applies to admins too. Work on a branch, push it, open a PR, and merge once it's green.

To reproduce a CI failure locally, run the same commands:

```
make build && make check
```

If it passes locally but fails in CI, look for differences in your environment. A local `.env` overrides the compose defaults, but CI has no `.env`. Rebuild without cache with `docker compose build --no-cache`.

CI uses only the dummy dev defaults from `docker-compose.yml`. It has no real secrets and does not deploy (ADR-0010). Deploys are manual.

## Settings and environment

- Settings: `config/settings/` (`base`, `dev`, `prod`, `test`).
- Environment variables are documented in `.env.example`. Dev defaults live in `docker-compose.yml`; copy `.env.example` to `.env` (or export a variable in your shell) to override them.
- Prod requires `SECRET_KEY` and `DATABASE_URL`.

## Shops on local domains

```
docker compose up
make seed        # in a second terminal
```

`make seed` creates two demo Shops (development only, safe to run again) and prints these URLs:

- http://kiezschnitt.localhost:8000/ (German) and http://kiezschnitt.localhost:8000/en/ (English)
- http://fadenlicht.localhost:8000/ (a second Shop with its own design)
- http://admin.localhost:8000/admin/ (the internal admin; login `demo` / `demo`)

If you set `WEB_PORT`, use that port instead of 8000.

`*.localhost` resolves to your machine automatically in Chrome, Firefox and curl. For other browsers, add this to `/etc/hosts`:

```
127.0.0.1 kiezschnitt.localhost www.kiezschnitt.localhost fadenlicht.localhost admin.localhost
```
