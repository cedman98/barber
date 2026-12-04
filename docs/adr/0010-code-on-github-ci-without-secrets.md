# Code and CI on GitHub; CI never holds secrets or deploy access

The code is in a GitHub repository, and GitHub Actions runs the quality gate (`make check`). This doesn't conflict with ADR-0006, because only source code and dummy test data go there, never Client data. ADR-0006 is about where Client data is hosted, backed up and processed. We chose GitHub over EU hosts for familiar tooling and free CI minutes. Codeberg's terms are aimed at free software, not private commercial code, and self-hosting Forgejo would mean running a server, a runner and backups before we even have production infrastructure. Fixtures, seeds and tests must only ever contain fictional data. The boundary that keeps this decision valid is that CI uses only dummy secrets and has no credentials for, or network access to, our Hetzner servers. If we ever want deploys to run from CI, reopen this decision first: at that point a US-operated runner would gain access to servers that hold Client data.

## Update, 3 Dec 2026

The repository is public for now, so that branch protection is available on the free plan. It becomes private again once we have GitHub Pro. It has no licence file, so all rights stay reserved. Being public does not change this decision's boundary: the code, fixtures and CI still hold no Client data and no real secrets, which was already required.
