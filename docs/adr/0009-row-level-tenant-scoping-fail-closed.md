# Tenant scoping is row-level, context-bound and fails closed

This decision implements ADR-0007. All Shops share one Postgres schema. Every Shop-owned table has a `shop` foreign key, and every Shop-owned model inherits from one base class, `ShopOwnedModel`, in `barber/tenancy/`. That class's only default manager filters to the **current Shop**.

## How it works

- **Middleware resolves the Shop.** It maps the request's Host to a `ShopDomain` and then to its Shop. It sets `request.shop` and a context variable (`contextvars`, so it is safe for threads and async code), and clears the variable after the response.
- **Unknown hosts.** A host that is neither a known `ShopDomain` nor the platform domain gets a plain 404 with no platform branding. This middleware runs first and does the host check, because Shop domains can't be listed in `ALLOWED_HOSTS` ahead of time.
- **Non-primary domains.** A request to a Shop's non-primary domain gets a 301 redirect to its primary domain.
- **Separate URL confs.** The platform domain serves only the internal admin, and Shop domains serve only the Site. Admin URLs therefore can't be routed on a Shop domain.
- **No current Shop means an error.** Querying a Shop-owned model with no current Shop raises an error. It never returns every Shop's rows, and it never returns an empty result silently.
- **Code outside a request** (management commands, the seed, future jobs) must enter `shop_context(shop)` explicitly.
- **Writes.** A new Shop-owned object takes its Shop from the context. Saving or deleting an object that belongs to another Shop raises an error.
- **The only escape hatch is `Model.unscoped`.** It may be used only in `barber/tenancy/`, migrations and tests. An architecture test fails the suite if `unscoped` or a hand-written Shop filter (such as `.filter(shop=`) appears anywhere else.
- **The internal admin uses the same layer.** An Operator picks the Shop they are working on, which is stored in the session. Every Shop-owned admin page inherits from one `ShopScopedAdmin` base, which runs inside that Shop's context. As a result, an ID from another Shop returns 404, and dropdown choices are limited to that Shop.

Most of our code is AI-written and only human-reviewed. Failing closed means that a forgotten scope shows up as a loud error in development, instead of a silent leak in production.

## Considered Options

- **Schema per Shop (django-tenants).** This gives the strongest isolation, but migrations would run once per Shop, deploys would be slow and could half-fail across dozens of Shops, the internal admin would have to switch schemas, and the library has fewer users. We rejected it.
- **Passing the Shop explicitly (`for_shop(shop)`).** This is exactly the "remember to filter" pattern that ADR-0007 forbids. We rejected it.
- **Postgres Row-Level Security** as a second lock under the ORM layer. Deferred, not rejected. It needs a separate database role, a per-request session variable, and care with connection pooling and migrations. It is the planned hardening step once this layer is proven.

## Consequences

- Shop-owned models that point at each other (for example a future Appointment pointing at a Client and a Service) must be checked so that both sides belong to the same Shop. This matters because Django follows such links with its unscoped base manager, and that manager has to stay unscoped so that cascades from Shop work. The base class does not enforce the check yet, because the skeleton has no such links. A tripwire test fails as soon as the first such link appears. Whoever adds it must add the same-Shop check, with tests.
- `loaddata` writes rows without going through `save()`, so it skips the Shop checks. Only Operators use it, and only with fixtures they trust.
- Deleting a Shop removes its data through cascades from `Shop`. This is how ADR-0008's 30-day deletion will work.
