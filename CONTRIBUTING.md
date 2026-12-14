# Contributing to GCScope

Thank you for helping improve GCScope. Bug reports, documentation changes,
tests, design feedback, and code contributions are welcome.

## Before opening an issue

- Search existing issues and discussions.
- Remove credentials, bucket names, project IDs, and object paths from logs.
- Include your operating system, Python version, GCScope version, and a minimal
  reproduction where possible.
- Report security vulnerabilities privately as described in `SECURITY.md`.

## Development setup

```bash
git clone https://github.com/TobyKillen/gcscope.git
cd gcscope
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
```

Authenticate only when manually exercising the live application:

```bash
gcloud auth application-default login
.venv/bin/gcscope
```

The automated test suite never requires live Google credentials or network
access.

## Quality checks

Run the same checks used by CI:

```bash
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy src
.venv/bin/pytest --cov=gcscope --cov-report=term-missing
.venv/bin/python -m build
```

Use `.venv/bin/ruff format .` to format changes.

## Pull requests

1. Create a focused branch from `master`.
2. Add tests for every behavioral change and regression fix.
3. Keep the application read-only unless the change has an explicit safety
   design and confirmation journey.
4. Update the README and changelog when user-facing behavior changes.
5. Ensure all quality checks pass.
6. Explain the user problem, approach, testing, and any security implications
   in the pull request.

Small, reviewable pull requests are preferred. Maintainers may request changes
to preserve the k9s-inspired interaction model and keyboard accessibility.

## Commit messages

Use a short imperative summary, for example:

```text
Add fuzzy project filtering
Fix cursor position after refresh
```

## Licence

By contributing, you agree that your contributions will be licensed under the
MIT License.
