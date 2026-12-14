# Security policy

## Supported versions

Until GCScope reaches 1.0, security fixes are provided for the latest release
only.

## Reporting a vulnerability

Do not open a public issue for suspected vulnerabilities. Use GitHub's private
security advisory feature for this repository, or contact the maintainer
privately through the contact method on their GitHub profile.

Include the affected version, reproduction steps, potential impact, and any
suggested mitigation. Do not include real access tokens, credential files,
private bucket names, project IDs, or object contents.

You should receive an acknowledgement within seven days. A fix and disclosure
timeline will be coordinated based on severity and complexity.

## Credential model

GCScope uses Google Application Default Credentials and requests read-only
storage and cloud-platform scopes. It does not read, print, log, copy, or store
token contents. Contributors must preserve this property unless a future
security-reviewed feature explicitly requires otherwise.
