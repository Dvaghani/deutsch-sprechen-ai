---
name: production-code
description: Use for every coding task (writing, changing, refactoring or reviewing code) so the result is production quality: tested, typed, validated, secure, and verified by running the checks.
---

# Production-quality code

The goal is code a senior engineer would approve in review without changes: correct, tested, readable, safe to run in production, and honestly reported. Speed matters less than not shipping something broken or half-done.

## Operating loop (every task)

1. **Understand.** Read the relevant code, `CLAUDE.md`, and any spec the task points to. Restate the goal and the acceptance criteria in 1-3 lines. If something is ambiguous and a wrong guess is expensive, ask one question; otherwise state the assumption and continue.
2. **Plan.** For changes touching more than one file, list the files and the order. Prefer several small, working steps over one big change.
3. **Test first where there is logic.** Write a failing test for the behaviour, then make it pass. Bug fixes always start with a test that reproduces the bug.
4. **Implement in small slices.** After each slice, the code builds and the tests pass.
5. **Verify by running things.** Run the formatter, linter, type checker and tests (the project's `check` command if it has one). Never say something passes without having run it. If a tool is missing or a check cannot run, say so plainly.
6. **Self-review** the diff against the Definition of done below and fix what fails.
7. **Report** in the format at the end of this skill.

## Definition of done

- [ ] Does what the acceptance criteria say, including error and edge cases
- [ ] Formatter, linter and type checker clean; all tests pass (actually run)
- [ ] New logic has unit tests; bug fixes have a regression test
- [ ] Inputs validated at every boundary; errors handled, never swallowed
- [ ] No secrets, personal data or raw user content in code or logs
- [ ] No placeholder code passed off as finished (no silent `pass`, fake data, or `TODO: implement` in a real path)
- [ ] No dead code, commented-out code, or debug prints left behind
- [ ] README / `CLAUDE.md` updated if commands, setup or conventions changed

## Design rules

- **Ports and adapters.** External things (LLMs, speech models, databases, HTTP APIs, the clock, the filesystem) sit behind small interfaces and are injected. Domain logic does no I/O, so it is testable without mocks of internals.
- **Validate at boundaries, trust types inside.** HTTP input, config, files, database rows and above all LLM output are parsed into typed models at the edge. Invalid data fails there with a clear error.
- **Small, single-purpose units.** Functions do one thing and are usually under 40 lines. Names state intent; no cryptic abbreviations.
- **No global mutable state.** Configuration comes from the environment through one typed settings object, loaded once.
- **Errors:** raise specific exception types with context; never use a bare `except` or an empty catch. Convert errors to user-facing messages only at the outer boundary, and log them once there.
- **Every network call and subprocess has a timeout.** Retry only idempotent operations, a bounded number of times, with backoff.
- **Clean up resources** with context managers, `finally` or RAII.
- **Dependencies:** prefer the standard library; add a package only when it clearly pays off, pin it, and name it in the report.
- **Build what was asked (YAGNI).** Add an extension point only where a second implementation is actually planned.
- **Performance:** measure before optimising. Load heavy resources (ML models, connection pools) once at startup. Keep CPU-heavy work off async event loops.
- If something must be left unfinished, make it raise an explicit `NotImplementedError` (or the language's equivalent) and list it under "Not done" in the report.

## Testing

- Unit tests are fast, deterministic and offline. Use fakes that implement the ports; don't mock private internals.
- Integration tests that need real models, network or hardware get a marker and are skipped by default.
- Test names describe behaviour, e.g. `test_pattern_resolves_after_three_correct_sessions`.
- Tests pass the same way on every machine and in CI: never depend on directory listing order, timezone, locale, the current date or machine speed. Sort listings, inject the clock, and give long UI flows an explicit timeout.
- Cover the edges: empty input, Unicode (umlauts, ß, emoji), boundaries, invalid input, timeouts, duplicate calls.
- Anything that depends on an LLM or ML model also gets an **eval set**: fixed inputs with expected properties, run as a script that reports a score. Re-run it after changing a prompt or model.

## Working with LLMs inside an application

- Prompts live in versioned files (one per task), not as strings scattered through code.
- Always request structured output and validate it against a schema. On failure, retry once with the validation error included, then raise a typed error.
- Never execute LLM output as code, SQL or shell commands.
- Log prompt id and version, latency and outcome. Never log secrets, and log full prompts only at debug level.
- Unit tests use recorded responses or fakes, never live calls.

## Security

- Secrets only from environment variables or a secret store. `.env` stays in `.gitignore`; ship a `.env.example`.
- Parameterised queries only; never build SQL from strings.
- Check the size, type and path of every upload or file read from user input.
- Log ids, not personal content (no raw text, audio or emails in logs).
- Restrict CORS, use least privilege, and install packages only from official registries.

## Observability

- Structured logging: one logger per module, correct levels, and a request or session id carried through a request.
- Log durations for slow operations (model inference, external calls) so they can be measured.

## Language standards

**Python**
- Python 3.12+, `uv` for environments and dependencies, all tool config in `pyproject.toml`.
- `ruff format` and `ruff check` (at least rule sets E, F, I, B, UP, SIM, RUF, S); `mypy --strict` or pyright strict.
- Full type hints. `Any` only at a boundary, with a comment saying why.
- Pydantic v2 for data crossing boundaries; frozen dataclasses for internal values.
- pytest (and pytest-asyncio). Aim for at least 85% coverage on domain logic.
- FastAPI: thin routers, dependencies via `Depends`, declared response models, model loading in `lifespan`, blocking inference in a thread or process pool.
- `pathlib` for paths, `logging` or `structlog` for output, no `print` outside scripts.
- Database: SQLAlchemy 2.0 with typed models behind a repository layer, with Alembic migrations from the first table.

**TypeScript / React**
- `strict: true` and `noUncheckedIndexedAccess`; ESLint and Prettier; no `any`.
- zod validation of every API response; one typed API client module.
- Small components and local state first. Every data view handles loading, error and empty states.
- Vitest and Testing Library. Accessible by default: labels, keyboard use, visible focus.

## Project hygiene

- One `check` command (Makefile, justfile or script) runs format check, lint, type check and tests for the whole repo.
- README covers what the project is, setup, run and test commands, and is kept working.
- `CLAUDE.md` records commands, layout and conventions; update it when they change.
- When committing (only when asked): small logical commits with Conventional Commit messages.
- Record a real choice between alternatives as one row in the "Fixed decisions" table of `CLAUDE.md`, with the reason in a few words. No separate design documents.

## Never do

- Claim tests or checks pass without running them.
- Push to a branch that deploys (here `main`) without a passing `make check`.
- Weaken or delete a test to make it pass, or skip a type error with an ignore comment without a reason.
- Catch-and-ignore exceptions, or return fake success.
- Hard-code secrets, file paths from one machine, or magic numbers without a named constant.
- Copy-paste the same logic into a third place instead of extracting it.
- Make large unrelated changes (renames, reformatting) inside a feature change.

## Report format

End every task with:

```
## Done
- What changed, by file or component (one line each)

## Verified
- Commands run and their results (e.g. `make check`: 48 passed, 0 failed; mypy clean)

## Not done / risks
- Anything stubbed, skipped, assumed or still uncertain

## Next
- The single most useful next step
```
