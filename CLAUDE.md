# Barber

A subscription platform for independent barbershops, starting in Berlin. Each Shop gets a bespoke, fully hosted Site and, optionally, a booking system. There is no marketplace and no commission, and every Shop owns its Clients.

## Read before working

- **[GLOSSARY.md](GLOSSARY.md)**: the canonical domain language. Use these terms exactly in code, UI copy, commits and conversation (Shop, Client, Barber, Plan, Appointment, Walk-in, Queue, Squeeze-in, Rota, Closure, Absence, and so on). Never call a Shop a "customer" or "user". If you need a term that isn't in the glossary, stop and ask before inventing one.
- **[docs/adr/](docs/adr/)**: decisions already made, and why. Do not "fix" anything an ADR explains. If a task seems to conflict with an ADR, stop and raise it instead of working around it.

## Product shape

- **Site Plan**: a bespoke Site per Shop (German + English). The design is hand-made per Shop, but all content (Services, prices, Opening Hours, Barbers, photos) is read from Shop data and never hard-coded (ADR-0003). In v1, we edit content ourselves on request through the Django admin.
- **Booking Plan**: the Site Plan plus online and staff-entered Appointments, the Walk-in Queue (with Squeeze-ins), the Rota (with Closures and Absences), Client Notes, Appointment Notes, Appointment outcomes (Completed / Cancelled / No-show), a Cancellation Cutoff set by each Shop, and confirmations by SMS or email (the Client chooses).
- Clients have no accounts. They identify themselves with name + phone, confirmed by a code or link.
- Every Shop differs through configuration, never per-Shop code (ADR-0002).

## v1 decisions

- Staff use **one shared login on one counter device** (a Shop computer or tablet). Per-Barber logins and a phone-optimised interface come later.
- Walk-ins are added to the Queue **by staff only**.
- Existing Appointments are **never auto-cancelled** by a Closure or Absence. The Shop is shown the affected Appointments and handles them.
- Per-Barber overrides of a Service's price and duration (including "doesn't offer it") are supported.

## Explicitly out of scope for v1

Do not build, scaffold or "prepare for" these unless asked:

- Online payments and deposits
- Marketplace or discovery of any kind (permanently ruled out: ADR-0001)
- Till / point of sale and product inventory
- Payroll and time tracking
- Marketing campaigns and loyalty schemes
- Importing existing Client data
- Remote Queue joining and live wait time on the Site
- WhatsApp notifications
- Self-serve content editing by Shops
- Languages beyond German and English (but all text must be translatable)

## Tech

- Django + Postgres monolith with server-rendered templates and HTMX/Alpine (ADR-0004).
- A single multi-tenant platform; each Shop is resolved by its domain (ADR-0005).
- EU-only: Hetzner, Docker Compose, Caddy with on-demand TLS, and an EU SMS provider behind one notification interface (ADR-0006).
- The code is in a GitHub repo (public for now, private again once we have GitHub Pro), and GitHub Actions runs `make check`. CI holds only dummy secrets and never deploys (ADR-0010).

## Non-negotiables

1. **Tenant scoping.** All access to Shop-owned data goes through the single tenant-scoping layer. Never filter by Shop by hand in a view (ADR-0007). A Client record belongs to exactly one Shop and is never linked across Shops (ADR-0005).
2. **Tests for availability and Queue logic.** Any change to availability, the Rota, Appointments or Queue logic includes thorough automated tests. AI may write them, but a human reviews them before merge.
3. **GDPR.** Collect only the Client data we need. Client Notes are internal but must be written as though the Client could read them, because they can request them.

## Orchestration

The main chat session is the **orchestrator**. It talks to the human, makes plans, briefs worker agents, reads their reports, and is the only one that commits. The team has explicitly asked for this delegation, to save the main session's tokens. Workers are defined in `.claude/agents/`:

| Agent | Model | Use for |
|---|---|---|
| `scout` | haiku | Read-only questions about the codebase or library docs that would need many reads or searches |
| `implementer` | sonnet | One fully specified multi-file or read-heavy code change |
| `test-writer` | sonnet | Tests written from the spec, especially for availability, Rota, Appointment, Queue and tenant isolation |
| `reviewer` | sonnet | Read-only review of the diff before every commit |
| `site-builder` | opus | A Shop's bespoke Site design and templates |

### When to delegate

- **Do it yourself** when the change is small and local (about one or two files and obvious). Briefing an agent costs more than making a three-line edit.
- **Delegate** when the work is token-heavy: lots of reading, multi-file changes, or long test and build output.
- **Domain and design decisions stay with the orchestrator and the human.** Glossary edits, ADRs, scope changes and product questions are never delegated. When a worker reports a blocker or a question, bring it to the human; don't decide it silently.

### Standard flow for a feature

1. If you need to learn the codebase, send `scout`.
2. For availability, Rota, Appointment or Queue logic: send `test-writer` with the behavioural spec **first**, then `implementer` to make those tests pass. A human reviews the tests.
3. Otherwise, send `implementer` (or `site-builder` for Site design work).
4. Send `reviewer` on the resulting diff. Fix the blockers and majors (yourself or via `implementer`), then re-review if the fixes were substantial.
5. Summarize for the human and commit when they approve.

### Briefing format (implementer, test-writer, site-builder)

Every brief must stand on its own, because workers start with no context from this chat:

```
GOAL: <what and why, one or two sentences>
DOMAIN: <relevant glossary terms and ADR numbers>
FILES: <likely files or areas, if known>
ACCEPTANCE: <concrete, checkable criteria>
VERIFY: <commands to run>
OUT OF BOUNDS: <what must not be touched>
```

Workers reply in a short, fixed report format. Don't ask them for full diffs or logs. If you need detail, read the specific file yourself or send `scout`.

### Parallelism and git

- One task at a time by default. Run workers in parallel (each with `isolation: "worktree"`) only when the tasks touch completely separate areas.
- Workers never commit, push or deploy. Only the orchestrator commits, after the reviewer has run and the human has approved.
- Nothing reaches `master` except through a pull request on GitHub with a green `check` run. CI ([.github/workflows/check.yml](.github/workflows/check.yml)) runs `make check` on every push and pull request, and branch protection enforces it for admins too. So: commit on a branch, push, open a PR, and merge once CI is green and the human has approved.
- CI holds only dummy secrets and never deploys (ADR-0010). Deploys stay manual.
- These limits are enforced, not just instructed. [.claude/hooks/agent_guard.py](.claude/hooks/agent_guard.py) is a `PreToolUse` hook that blocks worker agents from changing git state, using remote/deploy tools, reading `.env`, and editing `CLAUDE.md`, `GLOSSARY.md`, `docs/adr/` or `.claude/`. It also confines `test-writer` to test files, `site-builder` to `templates/`, `static/` and `locale/`, and keeps `scout`/`reviewer` read-only. The orchestrator is not restricted by it. When a worker reports an `[agent_guard]` denial, treat it as a signal: the task brief probably asked that worker to do something outside its role.

### Changing models later

Each worker's model is a single `model:` line in its file in `.claude/agents/`. If the team moves to a bigger plan (for example with Fable as orchestrator), move `reviewer` and `implementer` up to `opus` by changing that line. No other change is needed.
