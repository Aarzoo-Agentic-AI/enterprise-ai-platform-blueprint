# Security

## Scope

This repository is a reference architecture with minimal example code. It is **not a production product**, and its reference code should not be deployed as-is to handle real data. Each layer's `checklist.md` lists what to add before production use.

## Reporting a vulnerability

Please report security problems **privately**, not in a public issue:

- Use GitHub's **private vulnerability reporting**: the repository's **Security** tab → **Report a vulnerability**.

Include what you found, where (file and line, or the scenario), and how to reproduce it. This is a proof of concept, so there's no promise of a response or a fix. Reports are read, and if something is fixed, the reporter is credited unless they prefer otherwise.

Examples of what to report:
- A way to bypass a guardrail or sanitization step in the reference code.
- A pattern in the docs that, if followed, would leave a system open to attack.
- Secrets or personal data accidentally committed to the repo.

## Data rule

- Use only **synthetic data**, or **public datasets that contain no real personal data** (for example, datasets that are themselves synthetically generated).
- Before adding a public dataset, check its documentation and a sample of rows, and record in `benchmarks/DATASETS.md` how it was generated and why it contains no real personal data. If that can't be confirmed, don't use it.
- **Never commit secrets.** Use `.env` locally (it's ignored by git) and keep only placeholders in `.env.example`. Turn on pre-commit ([CONTRIBUTING.md](CONTRIBUTING.md#set-up)) to scan each commit with gitleaks; nothing scans automatically on GitHub. If a secret does get in, revoke it first, because it stays in the git history.
- Logs and audit output must never contain raw prompts or restored personal data.
