from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import google.auth.exceptions
import pytest

from gcscope import auth


def test_auth_requests_cloud_platform_scope() -> None:
    assert auth.SCOPES == ("https://www.googleapis.com/auth/cloud-platform",)


def test_discover_auth_prefers_explicit_project(monkeypatch: pytest.MonkeyPatch) -> None:
    credentials = Mock()
    monkeypatch.setattr(auth, "_discover_credentials", lambda: (credentials, "adc-project", "test"))
    monkeypatch.setattr(
        auth,
        "_gcloud_value",
        lambda key: "user@example.com" if key == "account" else "gcloud-project",
    )

    result = auth.discover_auth("explicit-project")

    assert result.credentials is credentials
    assert result.project == "explicit-project"
    assert result.account == "user@example.com"
    assert result.source == "test"


def test_discover_auth_project_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth, "_discover_credentials", lambda: (Mock(), "adc-project", "test"))
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "environment-project")
    monkeypatch.setenv("GCLOUD_PROJECT", "legacy-project")
    monkeypatch.setattr(auth, "_gcloud_value", lambda _: "gcloud-project")

    assert auth.discover_auth().project == "environment-project"


def test_discover_auth_falls_back_to_gcloud_project(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GCLOUD_PROJECT", raising=False)
    monkeypatch.setattr(auth, "_discover_credentials", lambda: (Mock(), None, "test"))
    monkeypatch.setattr(
        auth, "_gcloud_value", lambda key: "fallback-project" if key == "project" else None
    )

    assert auth.discover_auth().project == "fallback-project"


def test_discover_auth_reports_missing_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(**_: object) -> object:
        raise google.auth.exceptions.DefaultCredentialsError("missing")

    monkeypatch.setattr(auth, "_adc_paths", lambda: [])
    monkeypatch.setattr(auth.google.auth, "default", fail)
    monkeypatch.setattr(auth, "_gcloud_credentials", lambda: None)

    with pytest.raises(auth.CredentialError, match="application-default login"):
        auth.discover_auth()


def test_discover_auth_allows_missing_default_project(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GCLOUD_PROJECT", raising=False)
    monkeypatch.setattr(auth, "_discover_credentials", lambda: (Mock(), None, "test"))
    monkeypatch.setattr(auth, "_gcloud_value", lambda _: None)

    assert auth.discover_auth().project == ""


def test_gcloud_value_handles_missing_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth.subprocess, "run", Mock(side_effect=FileNotFoundError))
    assert auth._gcloud_value("project") is None


def test_gcloud_value_ignores_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        auth.subprocess,
        "run",
        Mock(return_value=Mock(stdout="(unset)\n", stderr="", returncode=0)),
    )
    assert auth._gcloud_value("project") is None


def test_discovery_prefers_explicit_credentials_file(monkeypatch: pytest.MonkeyPatch) -> None:
    credentials = Mock()
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/tmp/credentials.json")
    monkeypatch.setattr(auth, "_load_file", lambda path: (credentials, "file-project"))

    assert auth._discover_credentials() == (
        credentials,
        "file-project",
        "GOOGLE_APPLICATION_CREDENTIALS",
    )


def test_discovery_uses_gcloud_adc_before_ambient(monkeypatch: pytest.MonkeyPatch) -> None:
    credentials = Mock()
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setattr(auth, "_adc_paths", lambda: [Path("/adc.json")])
    monkeypatch.setattr(auth.Path, "is_file", lambda _: True)
    monkeypatch.setattr(auth, "_load_file", lambda path: (credentials, None))

    assert auth._discover_credentials() == (credentials, None, "gcloud ADC")


def test_discovery_falls_back_to_gcloud_user(monkeypatch: pytest.MonkeyPatch) -> None:
    credentials = Mock()
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setattr(auth, "_adc_paths", lambda: [])
    monkeypatch.setattr(
        auth.google.auth,
        "default",
        Mock(side_effect=google.auth.exceptions.DefaultCredentialsError("missing")),
    )
    monkeypatch.setattr(auth, "_gcloud_credentials", lambda: credentials)

    assert auth._discover_credentials() == (credentials, None, "gcloud user account")
