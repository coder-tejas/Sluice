# Conventions

- Python: `ruff` format + lint per service (`apps/api`, `apps/router`); CI
  enforces both. Narrow ignores cover FastAPI `Depends` defaults and
  boundary-level broad catches only.
- TypeScript: `tsc` strict, shared config in `tsconfig.base.json`.
- Commits: conventional commits (`feat:`, `fix:`, `docs:`, `infra:`).
- No secrets in git; placeholders only (see `.env.example`).
