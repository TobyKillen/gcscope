from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import google.auth
from google.auth.credentials import Credentials


@dataclass(frozen=True)
class AuthContext:
    credentials: Credentials
    project: str
    account: str | None
    source: str


class CredentialError(RuntimeError):
    pass


def _gcloud_value(key: str) -> str | None:
    try:
        result = subprocess.run(
            ["gcloud", "config", "get-value", key],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return None
    value = result.stdout.strip()
    return value if value and value != "(unset)" else None


def _credential_source() -> str:
    if os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        return "GOOGLE_APPLICATION_CREDENTIALS"
    adc_path = Path.home() / ".config/gcloud/application_default_credentials.json"
    if adc_path.is_file():
        return "gcloud ADC"
    return "environment"


def discover_auth(project_override: str | None = None) -> AuthContext:
    """Resolve ADC and project before the UI starts; never inspect token contents."""
    try:
        credentials, adc_project = google.auth.default(
            scopes=[
                "https://www.googleapis.com/auth/devstorage.read_only",
                "https://www.googleapis.com/auth/cloud-platform.read-only",
            ]
        )
    except google.auth.exceptions.DefaultCredentialsError as exc:
        raise CredentialError(
            "No Google credentials found. Run: gcloud auth application-default login"
        ) from exc

    project = (
        project_override
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or os.environ.get("GCLOUD_PROJECT")
        or adc_project
        or _gcloud_value("project")
    )
    if not project:
        raise CredentialError(
            "No GCP project selected. Run: gcloud config set project YOUR_PROJECT_ID"
        )

    return AuthContext(
        credentials=credentials,
        project=project,
        account=_gcloud_value("account"),
        source=_credential_source(),
    )
