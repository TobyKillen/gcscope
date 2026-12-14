from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any
from unittest.mock import Mock

import pytest

import gcscope.app as app_module
from gcscope.app import GCScope
from gcscope.auth import AuthContext
from gcscope.gcs import Entry, Project


class FakeGCS:
    def __init__(self, auth: AuthContext | None = None) -> None:
        self.auth = auth
        self.project_calls = 0
        self.bucket_calls = 0

    def list_projects(self) -> list[Project]:
        self.project_calls += 1
        return [
            Project("alpha-project", "Alpha", "1"),
            Project("beta-project", "Beta", "2"),
        ]

    def list_buckets(self) -> list[Entry]:
        self.bucket_calls += 1
        return [Entry("media-bucket", "bucket"), Entry("logs-bucket", "bucket")]

    def list_objects(self, bucket: str, prefix: str = "") -> list[Entry]:
        assert bucket == "media-bucket"
        if not prefix:
            return [Entry("images/", "prefix")]
        if prefix == "images/":
            return [
                Entry("images/2026/", "prefix"),
                Entry("images/logo.png", "object", size=1536),
            ]
        return [Entry("images/2026/photo.jpg", "object", size=2048)]


@pytest.fixture
def auth_context() -> AuthContext:
    return AuthContext(
        credentials=Mock(), project="configured-project", account="user@example.com", source="test"
    )


def run(coroutine: Coroutine[Any, Any, None]) -> None:
    asyncio.run(coroutine)


def test_app_starts_at_projects_and_navigates_full_hierarchy(
    monkeypatch: pytest.MonkeyPatch, auth_context: AuthContext
) -> None:
    monkeypatch.setattr(app_module, "GCSClient", FakeGCS)

    async def scenario() -> None:
        app = GCScope(auth_context)
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            assert app.view_mode == "projects"
            assert app.resource_table.row_count == 2

            await pilot.press("enter")
            await pilot.pause()
            assert app.view_mode == "resources"
            assert app.auth.project == "alpha-project"
            assert app.bucket is None

            await pilot.press("enter")
            await pilot.pause()
            assert app.bucket == "logs-bucket" or app.bucket == "media-bucket"

            if app.bucket == "logs-bucket":
                app.resource_table.move_cursor(row=1)
                app.bucket = None
                app.load_entries()
                await pilot.pause()
                await pilot.press("enter")
                await pilot.pause()

            assert app.bucket == "media-bucket"
            await pilot.press("enter")
            await pilot.pause()
            assert app.prefix == "images/"
            await pilot.press("enter")
            await pilot.pause()
            assert app.prefix == "images/2026/"

            for expected in [
                ("resources", "media-bucket", "images/"),
                ("resources", "media-bucket", ""),
                ("resources", None, ""),
                ("projects", None, ""),
            ]:
                await pilot.press("escape")
                await pilot.pause()
                assert (app.view_mode, app.bucket, app.prefix) == expected

    run(scenario())


def test_project_filter_and_escape(
    monkeypatch: pytest.MonkeyPatch, auth_context: AuthContext
) -> None:
    monkeypatch.setattr(app_module, "GCSClient", FakeGCS)

    async def scenario() -> None:
        app = GCScope(auth_context)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("/", "b", "e", "t", "a")
            await pilot.pause()
            assert app.resource_table.row_count == 1
            await pilot.press("escape")
            await pilot.pause()
            assert app.resource_table.row_count == 2
            assert app.filter_input.styles.display == "none"

    run(scenario())


def test_inline_command_completion_and_cancel(
    monkeypatch: pytest.MonkeyPatch, auth_context: AuthContext
) -> None:
    monkeypatch.setattr(app_module, "GCSClient", FakeGCS)

    async def scenario() -> None:
        app = GCScope(auth_context)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press(":", "p", "r", "o", "tab")
            await pilot.pause()
            assert app.command_input.value == "project"
            await pilot.press("tab")
            assert app.command_input.value == "projects"
            await pilot.press("shift+tab")
            assert app.command_input.value == "project"
            await pilot.press("escape")
            assert app.query_one("#command-bar").styles.display == "none"

    run(scenario())


def test_help_is_inline_view(monkeypatch: pytest.MonkeyPatch, auth_context: AuthContext) -> None:
    monkeypatch.setattr(app_module, "GCSClient", FakeGCS)

    async def scenario() -> None:
        app = GCScope(auth_context)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("?")
            assert app.view_mode == "help"
            assert len(app.screen_stack) == 1
            assert len(app.resource_table.columns) == 2
            await pilot.press("escape")
            assert app.view_mode == "projects"

    run(scenario())


def test_error_is_reported_inline(auth_context: AuthContext) -> None:
    app = GCScope(auth_context)
    app.status_label = Mock()
    app._show_error(RuntimeError("network unavailable"))
    app.status_label.update.assert_called_once()
    assert "network unavailable" in app.status_label.update.call_args.args[0]
    app.status_label.add_class.assert_called_once_with("error")


def test_command_dispatch(auth_context: AuthContext) -> None:
    app = GCScope(auth_context)
    app.switch_project = Mock()  # type: ignore[method-assign]
    app._enter_projects_view = Mock()  # type: ignore[method-assign]
    app.action_refresh = Mock()  # type: ignore[method-assign]
    app.action_filter = Mock()  # type: ignore[method-assign]
    app.action_help = Mock()  # type: ignore[method-assign]
    app.action_logs = Mock()  # type: ignore[method-assign]
    app.exit = Mock()  # type: ignore[method-assign]
    app._set_status = Mock()  # type: ignore[method-assign]

    app._run_command(":project target-project")
    app.switch_project.assert_called_once_with("target-project")
    app._run_command(":projects")
    app._enter_projects_view.assert_called_once()
    app._run_command(":refresh")
    app.action_refresh.assert_called_once()
    app._run_command(":filter")
    app.action_filter.assert_called_once()
    app._run_command(":help")
    app.action_help.assert_called_once()
    app._run_command(":logs")
    app.action_logs.assert_called_once()
    app._run_command(":quit")
    app.exit.assert_called_once()
    app._run_command(":not-a-command")
    app._set_status.assert_called_once()


def test_bucket_command_dispatch(auth_context: AuthContext) -> None:
    app = GCScope(auth_context)
    app._set_resource_columns = Mock()  # type: ignore[method-assign]
    app._update_crumb = Mock()  # type: ignore[method-assign]
    app.load_entries = Mock()  # type: ignore[method-assign]

    app._run_command(":bucket media")

    assert app.view_mode == "resources"
    assert app.bucket == "media"
    app._set_resource_columns.assert_called_once()
    app._update_crumb.assert_called_once()
    app.load_entries.assert_called_once()


def test_empty_command_is_ignored(auth_context: AuthContext) -> None:
    app = GCScope(auth_context)
    app._run_command(None)
    app._run_command("")
    app._run_command(":   ")


def test_diagnose_reports_auth_and_projects(
    monkeypatch: pytest.MonkeyPatch,
    auth_context: AuthContext,
    capsys: pytest.CaptureFixture[str],
    tmp_path: object,
) -> None:
    monkeypatch.setattr("sys.argv", ["gcscope", "--diagnose", "--log-file", f"{tmp_path}/log"])
    monkeypatch.setattr(app_module, "discover_auth", lambda _: auth_context)
    monkeypatch.setattr(app_module, "GCSClient", FakeGCS)

    app_module.main()

    output = capsys.readouterr().out
    assert "Authentication: OK (test)" in output
    assert "Project discovery: OK (2 projects)" in output
