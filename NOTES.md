# Engineering notes

## CI and packaging

- Keep CI's quality job on Python 3.13 to match `.pre-commit-config.yaml`. The
  compatibility job (on `main` and manual runs), `.python-version`, and
  `Dockerfile` use Python 3.12.
- The CI container scan fails on fixable high and critical security issues. If
  the slim base image falls behind Debian security updates, upgrade the affected
  packages in the runtime stage of `Dockerfile` and rebuild to verify.
- Keep `de-core-news-sm` in `pyproject.toml`. The pinned `zix` release needs it
  at runtime; if missing, `zix` tries to install it with `pip`, which the Docker
  image removes for security. Upstream `zix` should raise a clear missing-model
  error instead.

## Prompt and output handling

- Keep completeness rules specific to each mode. Condensed Leichte Sprache
  rewrites may leave out minor details, while complete rewrites and analyses
  must cover the whole text. Do not add a "do not shorten" rule to shared
  Leichte Sprache prompts.
- `strip_markdown` removes headings and bold or italic markers while keeping
  literal characters in text such as `Bürger*innen`, URLs, and email addresses.
  Known limits: escaped markers (`\*`), paired double underscores (`__`), and
  indented `#` headings can still be stripped, and long runs of unmatched `*` or
  `_` characters can be slow. Check both preservation and speed when changing
  these patterns.

## Offline and mutation tests

- Mutmut copies `_streamlit_app/` and `config.yaml` into `mutants/` (the app
  loads `config.yaml` relative to its source folder). Never copy `.env` or
  credentials.
- Streamlit's `AppTest` runs the script as `__main__`, while mutmut tracks
  `_streamlit_app.sprache-vereinfachen`. Keep direct function tests in
  `tests/test_app_functions.py` alongside `AppTest` UI tests so mutation testing
  covers app functions.
- Keep tests offline and isolated: mock OpenAI and ZIX at their boundaries, use
  fake model settings instead of `config.yaml`'s live list, block `.env`
  loading, clear Streamlit resource caches, and restore event logging.
- After editing tests, pass a function pattern to `uv run mutmut run` (or `'*'`
  for everything) so mutmut does not reuse cached results. After deleting a test
  file, delete `mutants/` first so old test copies are not left behind.
- Subprocess tests under mutmut (such as the loader shutdown test) must run with
  `uv run --active --offline --no-sync`, forward real mutant IDs, and unset
  `MUTANT_UNDER_TEST=stats` (mutmut's stats mode only works inside pytest).
