# AGENTS.md

- **Approvals**: `uv sync --locked`, local reads, reversible edits, and local checks are pre-approved. Ask before adding dependencies (assess alternatives, maintenance, license, and supply-chain risk), calling external services, or taking irreversible actions.
- **Tooling**: Use `uv run` or `make` targets (`make check`, `make mutate`); never invoke bare `python`, `pip`, `pytest`, or `ruff`.
- **Privacy & tests**: Default to minimal data exposure. When fixing a bug, reproduce it first; test observable contracts and never weaken assertions to pass.
- **Review & Git**: After substantial behavior, security, or contract changes, get one independent read-only review with file/line evidence. After code changes, suggest one conventional commit message.
