# Phase 10: CI on Windows, macOS and Linux

**Goal:** every check that runs on Linux also runs on Windows and macOS, so platform-only bugs are caught
before a user meets them. Prompted by a Windows-only failure found while running locally: replacing the
analysis status file while the progress poll was reading it failed with "Access is denied", and reports
stopped at random. Linux allows that replace, so CI never saw it.

## Steps

1. **OS matrix** (`ubuntu-latest`, `windows-latest`, `macos-latest`) for the backend, frontend and e2e
   jobs, with `fail-fast: false` so one platform's failure doesn't cancel the others.
2. **See every problem at once:** inside a job, each check runs even if an earlier one failed
   (`if: success() || failure()`), so a lint error doesn't hide a failing test.
3. **Cross-platform paths:** the e2e job creates the backend venv with a shell step that picks
   `venv/bin/python` or `venv/Scripts/python.exe`; `playwright.config.ts` does the same when it starts
   the backend.
4. **Line endings:** `.gitattributes` keeps text files LF on every platform, so a Windows checkout
   formats, parses and compares exactly like Linux.
5. Docker stays on Linux only (the images are Linux images).

## Checks

The workflow parses as valid YAML with the expected jobs and matrix; the Windows leg's steps run locally
on Windows (ruff, format check, pytest, tsc, ESLint, build, Playwright).

## Outcome (done)

- `.github/workflows/ci.yml`: backend, frontend and e2e run on `ubuntu-latest`, `windows-latest` and
  `macos-latest` with `fail-fast: false`; inside each job every check runs even after a failure; lint
  treats warnings as errors (`--max-warnings=0`); Playwright traces are uploaded per platform. Docker stays
  on Linux.
- e2e venv step picks the right Python path per platform; `playwright.config.ts` does the same.
- `.gitattributes`: LF line endings everywhere; images, fonts and Excel files marked binary.
- Fixes found on the way, each with a test: saves retry briefly when Windows reports the file busy
  (`core/sessions.py`); session cleanup only ever deletes folders named like a session id.
- Checks: the workflow parses with the expected jobs and matrix; on Windows locally, ruff, format check,
  253 backend tests (254 after the realistic-data fixes that followed), tsc, ESLint (0 warnings), build and Playwright 3/3 all pass. The macOS and Linux legs
  and the first real CI run happen on the next push to GitHub.
