from __future__ import annotations

from unittest.mock import Mock

import google.auth.exceptions
import pytest

from gcscope import auth


def test_discover_auth_prefers_explicit_project(monkeypatch: pytest.MonkeyPatch) -> None:
    credentials = Mock()
    monkeypatch.setattr(auth.google.auth, "default", lambda **_: (credentials, "adc-project"))
    monkeypatch.setattr(
        auth,
        "_gcloud_value",
        lambda key: "user@example.com" if key == "account" else "gcloud-project",
    )
    monkeypatch.setattr(auth, "_credential_source", lambda: "test")

    result = auth.discover_auth("explicit-project")

    assert result.credentials is credentials
    assert result.project == "explicit-project"
    assert result.account == "user@example.com"
    assert result.source == "test"


def test_discover_auth_project_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth.google.auth, "default", lambda **_: (Mock(), "adc-project"))
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "environment-project")
    monkeypatch.setenv("GCLOUD_PROJECT", "legacy-project")
    monkeypatch.setattr(auth, "_gcloud_value", lambda _: "gcloud-project")

    assert auth.discover_auth().project == "environment-project"


def test_discover_auth_falls_back_to_gcloud_project(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GCLOUD_PROJECT", raising=False)
    monkeypatch.setattr(auth.google.auth, "default", lambda **_: (Mock(), None))
    monkeypatch.setattr(
        auth, "_gcloud_value", lambda key: "fallback-project" if key == "project" else None
    )

    assert auth.discover_auth().project == "fallback-project"


def test_discover_auth_reports_missing_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(**_: object) -> object:
        raise google.auth.exceptions.DefaultCredentialsError("missing")

    monkeypatch.setattr(auth.google.auth, "default", fail)

    with pytest.raises(auth.CredentialError, match="application-default login"):
        auth.discover_auth()


def test_discover_auth_reports_missing_project(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GCLOUD_PROJECT", raising=False)
    monkeypatch.setattr(auth.google.auth, "default", lambda **_: (Mock(), None))
    monkeypatch.setattr(auth, "_gcloud_value", lambda _: None)

    with pytest.raises(auth.CredentialError, match="config set project"):
        auth.discover_auth()


def test_gcloud_value_handles_missing_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth.subprocess, "run", Mock(side_effect=FileNotFoundError))
    assert auth._gcloud_value("project") is None


def test_gcloud_value_ignores_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth.subprocess, "run", Mock(return_value=Mock(stdout="(unset)\n")))
    assert auth._gcloud_value("project") is None


def test_credential_source_prefers_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/tmp/credentials.json")
    assert auth._credential_source() == "GOOGLE_APPLICATION_CREDENTIALS"


def test_credential_source_falls_back_to_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setattr(auth.Path, "is_file", lambda _: False)
    assert auth._credential_source() == "environment"
