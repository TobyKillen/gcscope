from __future__ import annotations

import argparse
import logging
import re
from dataclasses import replace
from datetime import datetime
from typing import ClassVar, cast

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Footer, Input, Label, Static

from .auth import AuthContext, CredentialError, discover_auth
from .diagnostics import LOGGER_NAME, configure_logging, log_path, tail_log
from .gcs import Entry, GCSClient, Project

logger = logging.getLogger(LOGGER_NAME + ".app")

APP_CSS = """
Screen { background: #1e1e2e; color: #cdd6f4; }
#topbar { height: 3; background: #181825; border-bottom: solid #cba6f7; padding: 0 1; }
#brand { width: 1fr; content-align: left middle; text-style: bold; }
#project { width: auto; content-align: right middle; color: #a6e3a1; text-style: bold; }
#crumb { height: 3; padding: 1 2 0 2; color: #f9e2af; text-style: bold; }
#table { margin: 0 1; height: 1fr; background: #1e1e2e; border: round #45475a; }
#table > .datatable--header { background: #313244; color: #cba6f7; text-style: bold; }
#table > .datatable--cursor { background: #45475a; color: #f5e0dc; text-style: bold; }
#table > .datatable--hover { background: #313244; }
#filter { display: none; dock: bottom; height: 3; margin: 0 1; border: round #f9e2af; background: #181825; }
#command-bar { display: none; dock: bottom; height: 10; margin: 0 1; padding: 0 1; border: round #cba6f7; background: #181825; }
#command-input { height: 3; border: none; background: #181825; }
#command-suggestions { height: 5; color: #a6adc8; }
#status { dock: bottom; height: 2; padding: 0 2; background: #181825; color: #a6adc8; content-align: left middle; border-top: solid #313244; }
.error { color: #f38ba8; }
Footer { background: #11111b; color: #cdd6f4; }

ModalScreen { align: center middle; background: rgba(17, 17, 27, 0.76); }
.modal { width: 72; max-width: 92%; height: auto; max-height: 82%; padding: 1 2; border: tall #cba6f7; background: #181825; color: #cdd6f4; }
.modal-title { height: 2; color: #f9e2af; text-style: bold; }
.modal-hint { height: 2; color: #7f849c; }
.modal-input { margin: 1 0; border: round #a6e3a1; background: #1e1e2e; }
#project-picker { height: 30; }
#project-table { height: 1fr; border: round #45475a; background: #1e1e2e; }
#project-table > .datatable--header { background: #313244; color: #cba6f7; text-style: bold; }
#project-table > .datatable--cursor { background: #45475a; color: #f5e0dc; text-style: bold; }
"""

GOOGLE_BLUE = "#4285f4"
GOOGLE_RED = "#ea4335"
GOOGLE_YELLOW = "#fbbc04"
GOOGLE_GREEN = "#34a853"
SOFKA_MAUVE = "#cba6f7"
SOFKA_GREEN = "#a6e3a1"
SOFKA_YELLOW = "#f9e2af"
SOFKA_PEACH = "#fab387"
SOFKA_TEAL = "#94e2d5"
COMMANDS: dict[str, str] = {
    "buckets": "open the bucket resource view",
    "bucket": "open a bucket directly: :bucket NAME",
    "projects": "browse and search accessible projects",
    "project": "switch directly: :project PROJECT_ID",
    "refresh": "reload the current resource view",
    "filter": "filter resources in the current view",
    "help": "show keyboard and command help",
    "logs": "show recent authentication and API diagnostics",
    "quit": "exit GCScope",
}


def _brand() -> Text:
    logo = Text("● ", style=GOOGLE_BLUE)
    colors = [
        GOOGLE_BLUE,
        GOOGLE_RED,
        GOOGLE_YELLOW,
        GOOGLE_BLUE,
        GOOGLE_GREEN,
        GOOGLE_RED,
        GOOGLE_BLUE,
    ]
    for letter, color in zip("GCSCOPE", colors, strict=True):
        logo.append(letter, style=f"bold {color}")
    logo.append("  GCS explorer", style="dim #a6adc8")
    return logo


def _project_badge(project: str, account: str | None) -> Text:
    badge = Text("PROJECT ", style=f"bold {SOFKA_GREEN}")
    badge.append(project, style=f"bold {SOFKA_MAUVE}")
    if account:
        badge.append(f"  •  {account}", style="dim #a6adc8")
    return badge


class CommandInput(Input):
    BINDINGS: ClassVar = [
        Binding("tab", "complete_forward", "Complete", show=False),
        Binding("shift+tab", "complete_backward", "Previous", show=False),
    ]

    def action_complete_forward(self) -> None:
        cast("GCScope", self.app).action_complete_command(1)

    def action_complete_backward(self) -> None:
        cast("GCScope", self.app).action_complete_command(-1)


class GCScope(App[None]):
    CSS = APP_CSS
    TITLE = "GCScope"
    BINDINGS: ClassVar = [
        Binding("q", "quit", "Quit"),
        Binding("ctrl+c", "quit", "Quit", show=False),
        Binding("r", "refresh", "Refresh"),
        Binding("slash", "filter", "Filter"),
        Binding("colon", "command", "Command"),
        Binding("escape", "escape", "Cancel", show=False),
        Binding("backspace", "parent", "Back"),
        Binding("question_mark", "help", "Help"),
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
        Binding("g", "top", "Top", show=False),
        Binding("G", "bottom", "Bottom", show=False),
        Binding("ctrl+f", "page_down", "Page down", show=False),
        Binding("ctrl+b", "page_up", "Page up", show=False),
        Binding("tab", "complete_command(1)", "Complete", show=False),
        Binding("shift+tab", "complete_command(-1)", "Previous", show=False),
    ]

    def __init__(self, auth: AuthContext) -> None:
        super().__init__()
        self.auth = auth
        self.client = GCSClient(auth)
        self.bucket: str | None = None
        self.prefix = ""
        self.entries: list[Entry] = []
        self.projects: list[Project] = []
        self.view_mode = "projects"
        self.help_return_mode = "projects"
        self._refreshing = False
        self._last_refresh: datetime | None = None

    def compose(self) -> ComposeResult:
        self.project_label = Label(
            _project_badge(self.auth.project, self.auth.account), id="project"
        )
        self.crumb_label = Label("Buckets", id="crumb")
        self.resource_table: DataTable[object] = DataTable(
            id="table", cursor_type="row", zebra_stripes=True
        )
        self.filter_input = Input(placeholder="Filter names…", id="filter")
        self.command_input = CommandInput(placeholder=": command", id="command-input")
        self.command_suggestions = Static(id="command-suggestions")
        self.status_label = Label(f"Credentials: {self.auth.source}  •  Read only", id="status")
        with Horizontal(id="topbar"):
            yield Label(_brand(), id="brand")
            yield self.project_label
        yield self.crumb_label
        yield self.resource_table
        yield self.filter_input
        with Vertical(id="command-bar"):
            yield self.command_input
            yield self.command_suggestions
        yield self.status_label
        yield Footer()

    def on_mount(self) -> None:
        table = self.resource_table
        table.add_columns("TYPE", "NAME", "SIZE", "UPDATED", "CLASS")
        table.focus()
        self._enter_projects_view()
        self.set_interval(2.0, self._poll)

    @work(thread=True, exclusive=True, group="listing")
    def load_entries(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        self.call_from_thread(self._set_status, "↻ Refreshing…")
        try:
            entries = (
                self.client.list_buckets()
                if self.bucket is None
                else self.client.list_objects(self.bucket, self.prefix)
            )
        except Exception as exc:
            logger.exception("event=resource_refresh_failed")
            self.call_from_thread(self._show_error, exc)
            self._refreshing = False
            return
        self.call_from_thread(self._set_entries, entries)
        self._refreshing = False

    def _set_entries(self, entries: list[Entry]) -> None:
        self.entries = entries
        if self.view_mode != "resources":
            return
        query = self.filter_input.value
        visible = [entry for entry in entries if _filter_matches(entry.name, query)]
        self._render_entries(visible)
        self._last_refresh = datetime.now().astimezone()
        self.status_label.remove_class("error")
        noun = "buckets" if self.bucket is None else "items"
        self._set_status(
            f"{len(entries)} {noun}  •  updated {self._last_refresh:%H:%M:%S}  •  auto 2s  •  read only"
        )

    def _render_entries(self, entries: list[Entry]) -> None:
        table = self.resource_table
        cursor_row = table.cursor_row
        table.clear()
        if not entries:
            message = (
                "No buckets found in this project"
                if self.bucket is None
                else "This location is empty"
            )
            table.add_row("", message, "", "", "", key="__empty__")
            return
        for entry in entries:
            icon = {
                "bucket": Text("▣ BUCKET", style=f"bold {GOOGLE_BLUE}"),
                "prefix": Text("▸ PREFIX", style=f"bold {GOOGLE_YELLOW}"),
                "object": Text("· OBJECT", style=GOOGLE_GREEN),
            }[entry.kind]
            name = entry.name
            if self.prefix and name.startswith(self.prefix):
                name = name[len(self.prefix) :]
            table.add_row(
                icon,
                name,
                _human_size(entry.size),
                _display_time(entry.updated),
                entry.storage_class or "—",
                key=entry.name,
            )
        if table.row_count:
            table.move_cursor(row=min(cursor_row, table.row_count - 1))

    def _set_status(self, message: str) -> None:
        self.status_label.update(message)

    def _show_error(self, exc: Exception) -> None:
        self._set_status(f"Error: {exc}  •  press r to retry")
        self.status_label.add_class("error")

    def _poll(self) -> None:
        if len(self.screen_stack) == 1 and not self._refreshing:
            if self.view_mode == "projects":
                self.load_projects()
            elif self.view_mode == "resources":
                self.load_entries()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.data_table.id != "table":
            return
        if event.row_key.value is None:
            return
        if self.view_mode == "projects":
            project_id = str(event.row_key.value)
            if project_id != "__empty__":
                self.switch_project(project_id)
            return
        selected = next(
            (entry for entry in self.entries if entry.name == event.row_key.value), None
        )
        if selected is None or selected.kind == "object":
            return
        if selected.kind == "bucket":
            self.bucket, self.prefix = selected.name, ""
        else:
            self.prefix = selected.name
        self._update_crumb()
        self.load_entries()

    def _update_crumb(self) -> None:
        if self.view_mode == "projects":
            path = "Projects"
        elif self.bucket is None:
            path = f"Projects › {self.auth.project} › Buckets"
        elif not self.prefix:
            path = f"Projects › {self.auth.project} › {self.bucket}"
        else:
            path = f"Projects › {self.auth.project} › {self.bucket} › {self.prefix.rstrip('/')}"
        self.crumb_label.update(path)

    def action_parent(self) -> None:
        if self.view_mode == "help":
            self.view_mode = self.help_return_mode
            if self.view_mode == "projects":
                self._show_projects(self.projects)
            else:
                self._set_resource_columns()
                self._update_crumb()
                self._render_entries(self.entries)
            self.resource_table.focus()
            return
        if self.view_mode == "projects":
            return
        if self.bucket is None:
            self._enter_projects_view()
            return
        if self.prefix:
            parts = self.prefix.rstrip("/").split("/")[:-1]
            self.prefix = "/".join(parts) + ("/" if parts else "")
        else:
            self.bucket = None
        self._update_crumb()
        self.load_entries()

    def action_refresh(self) -> None:
        if self.view_mode == "projects":
            self.load_projects()
        else:
            self.load_entries()

    def action_command(self) -> None:
        command_bar = self.query_one("#command-bar")
        if command_bar.styles.display == "block":
            return
        self.filter_input.styles.display = "none"
        command_bar.styles.display = "block"
        self.command_input.value = ""
        self._show_command_matches("")
        self.command_input.focus()

    def _run_command(self, raw_command: str | None) -> None:
        if not raw_command:
            return
        parts = raw_command.removeprefix(":").strip().split(maxsplit=1)
        if not parts:
            return
        command = parts[0].casefold()
        argument = parts[1].strip() if len(parts) > 1 else ""
        if command in {"projects", "project", "proj", "po", "p", "ctx", "context"}:
            if argument:
                self.switch_project(argument)
            else:
                self._enter_projects_view()
        elif command in {"buckets", "bucket", "bu", "b"}:
            self.view_mode = "resources"
            self.bucket = argument or None
            self.prefix = ""
            self._set_resource_columns()
            self._update_crumb()
            self.load_entries()
        elif command in {"refresh", "reload", "r"}:
            self.action_refresh()
        elif command in {"filter", "search", "f"}:
            self.action_filter()
        elif command in {"help", "h", "?"}:
            self.action_help()
        elif command in {"logs", "log", "diagnostics", "diag"}:
            self.action_logs()
        elif command in {"quit", "q", "exit"}:
            self.exit()
        else:
            self._set_status(f"Unknown command :{command}  •  press ? for help")

    @work(thread=True, exclusive=True, group="projects")
    def load_projects(self) -> None:
        self.call_from_thread(self._set_status, "Discovering accessible projects…")
        try:
            projects = self.client.list_projects()
        except Exception as exc:
            logger.exception("event=project_refresh_failed")
            self.call_from_thread(self._show_error, exc)
            return
        self.call_from_thread(self._show_projects, projects)

    def _show_projects(self, projects: list[Project]) -> None:
        self.projects = projects
        self.view_mode = "projects"
        self.crumb_label.update("Projects")
        query = self.filter_input.value
        visible = [
            project
            for project in projects
            if _filter_matches(f"{project.name} {project.project_id} {project.number}", query)
        ]
        self._render_projects(visible)
        self._set_status(f"{len(projects)} projects  •  / filter  •  enter select")

    def _enter_projects_view(self) -> None:
        self.view_mode = "projects"
        self.bucket = None
        self.prefix = ""
        self.filter_input.value = ""
        self.crumb_label.update("Projects")
        self._render_projects(self.projects)
        self._set_status("Discovering accessible projects…")
        self.load_projects()

    def _render_projects(self, projects: list[Project]) -> None:
        table = self.resource_table
        cursor_row = table.cursor_row
        table.clear(columns=True)
        table.add_columns("", "PROJECT", "PROJECT ID", "NUMBER")
        for project in projects:
            table.add_row(
                Text("●", style=SOFKA_GREEN) if project.project_id == self.auth.project else "",
                project.name,
                project.project_id,
                project.number or "—",
                key=project.project_id,
            )
        if not projects:
            table.add_row("", "No matching projects", "", "", key="__empty__")
        if table.row_count:
            table.move_cursor(row=min(cursor_row, table.row_count - 1))

    def _set_resource_columns(self) -> None:
        self.resource_table.clear(columns=True)
        self.resource_table.add_columns("TYPE", "NAME", "SIZE", "UPDATED", "CLASS")

    def switch_project(self, project_id: str) -> None:
        self.view_mode = "resources"
        self.auth = replace(self.auth, project=project_id)
        self.client = GCSClient(self.auth)
        self.bucket = None
        self.prefix = ""
        self.filter_input.value = ""
        self.project_label.update(_project_badge(project_id, self.auth.account))
        self._set_resource_columns()
        self._update_crumb()
        self.load_entries()

    def action_filter(self) -> None:
        if self.view_mode == "help":
            return
        widget = self.filter_input
        self.query_one("#command-bar").styles.display = "none"
        widget.styles.display = "block"
        widget.value = ""
        widget.focus()

    def action_escape(self) -> None:
        command_bar = self.query_one("#command-bar")
        if command_bar.styles.display == "block":
            command_bar.styles.display = "none"
            self.command_input.value = ""
            self.resource_table.focus()
            self._set_status("Command cancelled")
            return
        widget = self.filter_input
        if widget.styles.display == "block":
            widget.value = ""
            widget.styles.display = "none"
            if self.view_mode == "projects":
                self._render_projects(self.projects)
                count = len(self.projects)
                noun = "projects"
            else:
                self._render_entries(self.entries)
                count = len(self.entries)
                noun = "items"
            self.resource_table.focus()
            self._set_status(f"{count} {noun}  •  filter cleared")
            return
        self.action_parent()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "command-input":
            body = event.value.removeprefix(":").strip()
            command = body.split(maxsplit=1)[0].casefold() if body else ""
            self._show_command_matches(command)
            return
        if event.input.id != "filter":
            return
        term = event.value
        if self.view_mode == "projects":
            self._render_projects(
                [
                    project
                    for project in self.projects
                    if _filter_matches(
                        f"{project.name} {project.project_id} {project.number}", term
                    )
                ]
            )
        else:
            self._render_entries(
                [entry for entry in self.entries if _filter_matches(entry.name, term)]
            )

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "command-input":
            self.query_one("#command-bar").styles.display = "none"
            self.resource_table.focus()
            self._run_command(event.value)
            return
        if event.input.id != "filter":
            return
        self.filter_input.styles.display = "none"
        self.resource_table.focus()

    def action_help(self) -> None:
        self.help_return_mode = self.view_mode
        self.view_mode = "help"
        self.crumb_label.update("Help")
        table = self.resource_table
        table.clear(columns=True)
        table.add_columns("KEY", "ACTION")
        for key, action in [
            (":", "command mode / switch views"),
            ("/", "filter current view; ! inverse, ~ fuzzy, /regex/"),
            ("enter", "open selected bucket or prefix"),
            ("esc", "clear mode or go back"),
            ("j/k  ↑/↓", "move selection"),
            ("g/G", "first / last row"),
            ("ctrl-f / ctrl-b", "page forward / back"),
            ("r", "refresh current view"),
            (":buckets  :bu", "bucket view"),
            (":projects  :ctx", "project/context view"),
            (":q  ctrl-c", "quit"),
        ]:
            table.add_row(Text(key, style=f"bold {SOFKA_MAUVE}"), action)
        self._set_status("Help  •  esc to return")

    def action_logs(self) -> None:
        self.help_return_mode = self.view_mode
        self.view_mode = "help"
        self.crumb_label.update("Diagnostics")
        table = self.resource_table
        table.clear(columns=True)
        table.add_columns("RECENT DIAGNOSTIC EVENTS")
        for line in tail_log():
            table.add_row(line)
        self._set_status(f"Log: {log_path()}  •  esc to return")

    def _command_matches(self, prefix: str) -> list[str]:
        return [command for command in COMMANDS if command.startswith(prefix)]

    def _show_command_matches(self, prefix: str) -> None:
        matches = self._command_matches(prefix)
        if not matches:
            content = "[#f38ba8]No matching commands[/#f38ba8]"
        else:
            content = "  ".join(f"[#cba6f7]:{command}[/#cba6f7]" for command in matches)
        self.command_suggestions.update(content)

    def action_complete_command(self, direction: int = 1) -> None:
        if self.query_one("#command-bar").styles.display != "block":
            return
        raw = self.command_input.value
        has_colon = raw.startswith(":")
        body = raw.removeprefix(":")
        if " " in body:
            return
        prefix = body.casefold()
        matches = self._command_matches(prefix)
        if prefix in COMMANDS:
            matches = [
                command
                for command in COMMANDS
                if command.startswith(prefix) or prefix.startswith(command)
            ]
        if not matches:
            return
        common = _common_prefix(matches)
        if len(common) > len(prefix):
            completion = common
        elif prefix in matches and len(matches) > 1:
            index = matches.index(prefix)
            completion = matches[(index + direction) % len(matches)]
        else:
            completion = matches[0] if direction > 0 else matches[-1]
        self.command_input.value = (":" if has_colon else "") + completion
        self.command_input.cursor_position = len(self.command_input.value)

    def action_cursor_down(self) -> None:
        self.resource_table.action_cursor_down()

    def action_cursor_up(self) -> None:
        self.resource_table.action_cursor_up()

    def action_top(self) -> None:
        self.resource_table.move_cursor(row=0)

    def action_bottom(self) -> None:
        if self.resource_table.row_count:
            self.resource_table.move_cursor(row=self.resource_table.row_count - 1)

    def action_page_down(self) -> None:
        self.resource_table.action_page_down()

    def action_page_up(self) -> None:
        self.resource_table.action_page_up()


def _common_prefix(values: list[str]) -> str:
    if not values:
        return ""
    prefix = values[0]
    for value in values[1:]:
        while prefix and not value.startswith(prefix):
            prefix = prefix[:-1]
    return prefix


def _filter_matches(value: str, query: str) -> bool:
    query = query.strip()
    if not query:
        return True
    inverse = query.startswith("!")
    if inverse:
        query = query[1:].lstrip()
    fuzzy = query.startswith("~") or query.startswith("-f ")
    if query.startswith("~"):
        query = query[1:]
    elif query.startswith("-f "):
        query = query[3:]

    haystack = value.casefold()
    needle = query.casefold()
    if fuzzy:
        chars = iter(haystack)
        matched = all(any(char == candidate for candidate in chars) for char in needle)
    elif len(query) > 2 and query.startswith("/") and query.endswith("/"):
        try:
            matched = re.search(query[1:-1], value, re.IGNORECASE) is not None
        except re.error:
            matched = False
    elif "|" in query:
        try:
            matched = re.search(query, value, re.IGNORECASE) is not None
        except re.error:
            matched = needle in haystack
    else:
        matched = needle in haystack
    return not matched if inverse else matched


def _human_size(size: int | None) -> str:
    if size is None:
        return "—"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return "—"


def _display_time(value: datetime | None) -> str:
    return value.astimezone().strftime("%Y-%m-%d %H:%M") if value else "—"


def main() -> None:
    parser = argparse.ArgumentParser(description="Browse Google Cloud Storage from your terminal")
    parser.add_argument("--project", help="override the detected Google Cloud project")
    parser.add_argument("--diagnose", action="store_true", help="test auth and project discovery")
    parser.add_argument("--debug", action="store_true", help="enable verbose diagnostic logging")
    parser.add_argument("--log-file", help="override the diagnostic log path")
    args = parser.parse_args()
    try:
        diagnostic_log = configure_logging(args.log_file, debug=args.debug)
    except OSError as exc:
        parser.exit(2, f"gcscope: unable to create diagnostic log: {exc}\n")
    try:
        auth = discover_auth(args.project)
    except CredentialError as exc:
        parser.exit(2, f"gcscope: AUTH FAILED: {exc}\nDiagnostic log: {diagnostic_log}\n")
    if args.diagnose:
        print(f"Authentication: OK ({auth.source})")
        print(f"Active gcloud account: {auth.account or 'not configured'}")
        print(f"Default project: {auth.project or 'not configured (not required)'}")
        try:
            projects = GCSClient(auth).list_projects()
        except Exception as exc:
            logger.exception("event=diagnosis_failed")
            parser.exit(
                1,
                f"Project discovery: FAILED ({type(exc).__name__}: {exc})\n"
                f"Diagnostic log: {diagnostic_log}\n",
            )
        print(f"Project discovery: OK ({len(projects)} projects)")
        print(f"Diagnostic log: {diagnostic_log}")
        return
    GCScope(auth).run()


if __name__ == "__main__":
    main()
