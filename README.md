# GCScope

[![CI](https://github.com/TobyKillen/gcscope/actions/workflows/ci.yml/badge.svg)](https://github.com/TobyKillen/gcscope/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-cba6f7.svg)](LICENSE)

A fast, keyboard-first terminal viewer for Google Cloud Storage. GCScope uses
Google Application Default Credentials already configured on your machine and
starts in read-only mode.

![GCScope listing the contents of a bucket folder, using demo data](docs/screenshot.png)

GCScope starts at the project list. The navigation hierarchy is:

```text
Projects → Buckets → Bucket root → Folder → Nested folder → Files
```

Use `/` to filter the current level, `Enter` to drill in, and `Esc` to move
back exactly one level. Repeated `Esc` always returns to Projects.

## Run locally

### Standalone binary

Download the archive for your operating system and architecture from the
[latest GitHub release](https://github.com/TobyKillen/gcscope/releases/latest),
extract it, and place `gcscope` (or `gcscope.exe`) somewhere on your `PATH`.
Every release includes a `SHA256SUMS` manifest for integrity verification.

### Python tool

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/gcscope
```

GCScope tries Google authentication in this order:

1. `GOOGLE_APPLICATION_CREDENTIALS` (service account, external account, or workload identity)
2. gcloud Application Default Credentials
3. the standard ADC chain (including attached compute/service identities)
4. the active `gcloud auth login` user account

For local development, either login method works:

```bash
gcloud auth application-default login
# or
gcloud auth login
```

No default project is required to browse projects. You can optionally set one with
`gcloud config set project YOUR_PROJECT_ID` or override it with
`gcscope --project PROJECT_ID`.

GCScope requests the standard Google Cloud `cloud-platform` OAuth scope so that
credential discovery works consistently across organisations. The application
itself remains read-only: it only calls list/get APIs and does not inspect or
store credential contents.

## Diagnostics

Run a non-interactive authentication and project-discovery check:

```bash
gcscope --diagnose --debug
```

GCScope writes a rotating, token-redacted diagnostic log to
`~/.local/state/gcscope/gcscope.log` on macOS/Linux and the local application-data
directory on Windows. Use `--log-file PATH` to override it. Inside the TUI,
`:logs` shows the latest events. Logs include each authentication method attempted,
HTTP status codes, Google API error bodies, pagination, fallback decisions, and
project counts; access tokens and credential contents are never logged.

## Keys

| Key | Action |
| --- | --- |
| `j` / `k`, arrows | Move |
| `Enter` | Open bucket or prefix |
| `Backspace` | Go back |
| `Esc` | Clear the active mode or move back one level |
| `/` | Filter the current view |
| `:` | Open the command palette |
| `r` | Refresh |
| `?` | Toggle help |
| `q` | Quit |

## Commands

Press `:` to enter the inline command mode. Like k9s and Sofka, routine input
stays attached to the resource view instead of opening a modal.

Commands support live suggestions and shell-style completion. Press `Tab` to
complete or cycle matching commands and `Shift+Tab` to cycle backwards.

- `:projects` — browse and search all accessible projects
- `:project PROJECT_ID` — switch directly to a project
- `:po`, `:proj`, `:p` — short aliases for the project picker
- `:buckets`, `:bu` — return to the selected project's buckets
- `:bucket BUCKET_NAME` — open a bucket directly
- `:refresh` — reload the current view
- `:filter` — filter the current bucket or prefix
- `:help` — show keyboard and command help
- `:quit` — exit GCScope

The interaction model follows familiar k9s conventions: `:` enters command
mode, `/` starts filtering, `Esc` cancels and clears the active filter, and
`j`/`k` or the arrow keys move through resources.

The resource view refreshes asynchronously every two seconds. The last
successful refresh time is displayed in the status bar; API requests never
block keyboard input or terminal rendering.

The default palette follows Sofka's Catppuccin Mocha styling. Project selection,
commands, filters, help, errors, and refresh feedback all remain in the main
terminal view. Modal dialogs are reserved for future destructive-action
confirmations.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy src
.venv/bin/pytest --cov=gcscope --cov-report=term-missing
.venv/bin/python -m build
```

Tests use deterministic fake Google APIs and do not require credentials or
network access. See [CONTRIBUTING.md](CONTRIBUTING.md) for the complete
development and pull-request process.

## Contributing and support

- Read the [contribution guide](CONTRIBUTING.md).
- Follow the [code of conduct](CODE_OF_CONDUCT.md).
- Report vulnerabilities using the private process in [SECURITY.md](SECURITY.md).
- File reproducible bugs and feature proposals using the GitHub issue templates.

## Licence

GCScope is released under the [MIT License](LICENSE).

