# Baseline sanity check

Date: 2026-12-04
Source revision: `3396f55` (Add device and alert analytics)

## Results

- Backend: `python -m pytest -q tests` passed, 28 tests, using the root `.venv` after installing `requirements.txt`.
- Frontend: `npm ci` completed and reported zero vulnerabilities; `npm run build` passed TypeScript checking and the Vite production build.
- Editor diagnostics reported no errors.

## Observations

- The root virtual environment initially lacked backend dependencies; the project-local environment also lacked `structlog`. The frontend dependencies were initially absent.
- The frontend has no automated test script. The build does not verify browser behavior or a running frontend-to-backend integration.
- `npm ci` warned that the `esbuild` postinstall script was not covered by the local npm allowScripts configuration; the build nevertheless passed.
- The repository tracks virtual-environment files. Four project-local environment files had pre-existing modifications, and the root `.venv` was untracked; these were excluded from the baseline commit.