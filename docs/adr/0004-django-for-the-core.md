# Django + Postgres for the core platform

We build the platform as a Django monolith on Postgres, with server-rendered templates and HTMX/Alpine for interactivity, and add isolated JS components only for screens that need them. The team knows Python best, and the highest-risk code is availability logic (double bookings, the Rota, Walk-ins mixed with Appointments) and GDPR-sensitive Client data, so that code must be written in a language the team can read and review, even though much of it is AI-assisted. The Django admin also serves directly as our internal tool for editing Shop content on request.

## Considered Options

- **Full TypeScript (Next.js)**: one language end to end and a stronger UI ecosystem, but the core logic would be written in a language the team reviews less confidently.
- **FastAPI + separate JS frontend**: two codebases and two deployments for a three-person team, with no admin panel included.
