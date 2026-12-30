# Changelog

All notable changes to GCScope will be documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project intends
to use [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- Allow Textual versions up to 8.

## [1.0.3] - 2026-12-14

### Changed

- Request the standard `cloud-platform` OAuth scope for every Google credential
  source while keeping all GCScope operations read-only.

## [1.0.2] - 2026-12-14

### Added

- Token-redacted rotating audit logs for authentication, Google API calls, errors,
  pagination, fallback decisions, and resource counts.
- `--diagnose`, `--debug`, and `--log-file` command-line diagnostics.
- An inline `:logs` view for recent diagnostic events.

## [1.0.1] - 2026-12-14

### Fixed

- Support explicit credential files, gcloud ADC, ambient ADC/service identities, and
  active gcloud user sessions in a deterministic order.
- Allow the project browser to start without a configured default project.
- Fall back to `gcloud projects list` when Resource Manager project discovery is
  unavailable or unexpectedly empty.

## [1.0.0] - 2026-12-14

### Added

- Read-only, keyboard-first GCS terminal browser.
- Project → bucket → nested prefix → object navigation.
- k9s-inspired command, filter, help, and back-navigation journeys.
- Application Default Credentials preflight and project discovery.
- Asynchronous refresh with a two-second interval.
- Catppuccin Mocha-inspired terminal palette.
- Automated tests, coverage enforcement, linting, typing, packaging, and CI.

[Unreleased]: https://github.com/TobyKillen/gcscope/compare/v1.0.3...HEAD
[1.0.3]: https://github.com/TobyKillen/gcscope/compare/v1.0.2...v1.0.3
[1.0.2]: https://github.com/TobyKillen/gcscope/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/TobyKillen/gcscope/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/TobyKillen/gcscope/releases/tag/v1.0.0
