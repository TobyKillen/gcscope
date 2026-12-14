from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import google.auth
import google.auth.exceptions
from google.auth.credentials import Credentials
from google.oauth2.credentials import Credentials as UserCredentials

from .diagnostics import LOGGER_NAME

SCOPES = (
    "https://www.googleapis.com/auth/devstorage.read_only",
    "https://www.googleapis.com/auth/cloud-platform.read-only",
)
logger = logging.getLogger(LOGGER_NAME + ".auth")


@dataclass(frozen=True)
class AuthContext:
    credentials: Credentials
    project: str
    account: str | None
    source: str


class CredentialError(RuntimeError):
    pass


def _run_gcloud(*args: str, timeout: int = 10) -> str | None:
    safe_command = " ".join(args[:2])
    logger.debug("event=gcloud_start command=%r", safe_command)
    try:
        result = subprocess.run(
            ["gcloud", *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        logger.warning("event=gcloud_unavailable command=%r reason=not_found", safe_command)
        return None
    except subprocess.SubprocessError as exc:
        logger.warning(
            "event=gcloud_failed command=%r error_type=%s error=%r",
            safe_command,
            type(exc).__name__,
            str(exc),
        )
        return None
    if result.returncode:
        logger.warning(
            "event=gcloud_failed command=%r returncode=%s stderr=%r",
            safe_command,
            result.returncode,
            result.stderr.strip()[:1000],
        )
        return None
    logger.debug("event=gcloud_success command=%r", safe_command)
    value = result.stdout.strip()
    return value or None


def _gcloud_value(key: str) -> str | None:
    value = _run_gcloud("config", "get-value", key)
    return value if value and value != "(unset)" else None


def _adc_paths() -> list[Path]:
    configured = os.environ.get("CLOUDSDK_CONFIG")
    paths = [Path(configured)] if configured else []
    if os.name == "nt" and os.environ.get("APPDATA"):
        paths.append(Path(os.environ["APPDATA"]) / "gcloud")
    paths.append(Path.home() / ".config" / "gcloud")
    return [path / "application_default_credentials.json" for path in paths]


def _load_file(path: Path) -> tuple[Credentials, str | None]:
    credentials, project = google.auth.load_credentials_from_file(  # type: ignore[no-untyped-call]
        str(path), scopes=SCOPES
    )
    return credentials, project


def _gcloud_refresh_handler(_request: Any, _scopes: Any = None) -> tuple[str, datetime]:
    token = _run_gcloud("auth", "print-access-token", timeout=30)
    if not token:
        raise google.auth.exceptions.RefreshError(  # type: ignore[no-untyped-call]
            "gcloud could not issue an access token"
        )
    return token, datetime.now(UTC) + timedelta(minutes=50)


def _gcloud_credentials() -> Credentials | None:
    token = _run_gcloud("auth", "print-access-token", timeout=30)
    if not token:
        return None
    return UserCredentials(  # type: ignore[no-untyped-call]
        token=token,
        scopes=SCOPES,
        expiry=datetime.now(UTC) + timedelta(minutes=50),
        refresh_handler=_gcloud_refresh_handler,
    )


def _discover_credentials() -> tuple[Credentials, str | None, str]:
    """Try supported Google credential sources in a stable, visible order."""
    explicit = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if explicit:
        logger.info("event=auth_attempt method=GOOGLE_APPLICATION_CREDENTIALS")
        try:
            credentials, project = _load_file(Path(explicit))
            logger.info("event=auth_selected method=GOOGLE_APPLICATION_CREDENTIALS")
            return credentials, project, "GOOGLE_APPLICATION_CREDENTIALS"
        except (OSError, ValueError, google.auth.exceptions.GoogleAuthError) as exc:
            logger.warning(
                "event=auth_rejected method=GOOGLE_APPLICATION_CREDENTIALS error_type=%s error=%r",
                type(exc).__name__,
                str(exc),
            )

    for path in _adc_paths():
        if path.is_file() and str(path) != explicit:
            logger.info("event=auth_attempt method=gcloud_ADC path=%r", str(path))
            try:
                credentials, project = _load_file(path)
                logger.info("event=auth_selected method=gcloud_ADC")
                return credentials, project, "gcloud ADC"
            except (OSError, ValueError, google.auth.exceptions.GoogleAuthError) as exc:
                logger.warning(
                    "event=auth_rejected method=gcloud_ADC error_type=%s error=%r",
                    type(exc).__name__,
                    str(exc),
                )

    logger.info("event=auth_attempt method=standard_ADC")
    try:
        credentials, project = google.auth.default(scopes=SCOPES)
        logger.info("event=auth_selected method=standard_ADC")
        return credentials, project, "Google ADC environment"
    except google.auth.exceptions.DefaultCredentialsError as exc:
        logger.warning(
            "event=auth_rejected method=standard_ADC error_type=%s error=%r",
            type(exc).__name__,
            str(exc),
        )

    logger.info("event=auth_attempt method=gcloud_user")
    gcloud_credentials = _gcloud_credentials()
    if gcloud_credentials is not None:
        logger.info("event=auth_selected method=gcloud_user")
        return gcloud_credentials, None, "gcloud user account"

    logger.error("event=auth_failed reason=no_usable_credentials")
    raise CredentialError(
        "No usable Google credentials found. Run `gcloud auth application-default login` "
        "or `gcloud auth login`, then try again."
    )


def discover_auth(project_override: str | None = None) -> AuthContext:
    """Resolve credentials and an optional default project without storing secrets."""
    credentials, adc_project, source = _discover_credentials()
    project = (
        project_override
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or os.environ.get("GCLOUD_PROJECT")
        or adc_project
        or _gcloud_value("project")
        or ""
    )
    account = _gcloud_value("account")
    logger.info(
        "event=auth_ready source=%r account_configured=%s default_project_configured=%s",
        source,
        bool(account),
        bool(project),
    )
    return AuthContext(
        credentials=credentials,
        project=project,
        account=account,
        source=source,
    )
