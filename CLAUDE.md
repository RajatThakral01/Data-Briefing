# Working notes for AI coding assistants

Read `docs/PROJECT_CONTEXT.md` first: it maps the whole project.

## Commands
- Backend (from `backend/`): `./venv/bin/python -m pytest`, `./venv/bin/python -m ruff check .`,
  `./venv/bin/python -m ruff format .`. Run the server with `./venv/bin/python -m uvicorn app.main:app --port 8000`
  (call the venv's python with `-m`: its script shims hold absolute paths).
- Frontend (from `frontend/`): `npx tsc --noEmit`, `npm run lint`, `npm run build`, `npm run e2e`.
- Both servers for development: `./start.sh`. Set `LIMIT_*_PER_DAY=0` locally so the demo limits don't block you.

## Rules of this codebase
- **Numbers never come from the model.** Claude writes text with placeholders (`{f1.change}`, `{r1.c2}`);
  code fills them in and `app/ai/numbers.py` rejects digits Claude typed. Keep it that way for any new AI text.
- **Every Claude call goes through `app/ai/client.py::generate_structured`** and must have a fallback that
  works without AI (catch `AIUnavailableError`). Model: `claude-haiku-5-5` only.
- **Private values never reach Claude or the page unmasked.** Use `privacy/masking.py`; respect
  `Sensitivity.is_private`; never report groups under `MIN_GROUP_ROWS` (10).
- Ask AI SQL is untrusted: change `app/ask/validator.py` only with tests in `tests/test_ask.py`.
- Plain language in everything a user reads, including error messages (`AppError(code, message, status)`).
- Settings live in `app/config.py` only. Frontend brand text lives in `frontend/lib/brand.ts`.
- Each build phase gets a plan in `docs/plans/` before work starts and an outcome note after.
- Tests use a fake Claude (`tests/conftest.py`); never call the real API from tests. Evals in `scripts/` do,
  and cost money: run them only on purpose.
- Never print or commit `.env`.
