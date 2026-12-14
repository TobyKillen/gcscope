from datetime import UTC, datetime

from gcscope.app import _common_prefix, _display_time, _filter_matches, _human_size


def test_human_size() -> None:
    assert _human_size(None) == "—"
    assert _human_size(0) == "0 B"
    assert _human_size(1536) == "1.5 KB"
    assert _human_size(1024**2) == "1.0 MB"
    assert _human_size(1024**3) == "1.0 GB"
    assert _human_size(1024**4) == "1.0 TB"


def test_display_time() -> None:
    value = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)
    assert _display_time(value).startswith("2026-01-02")


def test_common_prefix() -> None:
    assert _common_prefix(["project", "projects"]) == "project"
    assert _common_prefix(["filter", "help"]) == ""


def test_k9s_style_filters() -> None:
    assert _filter_matches("production-archive", "archive")
    assert _filter_matches("production-archive", "prod|stage")
    assert _filter_matches("production-archive", "~pdar")
    assert _filter_matches("production-archive", "/^production/")
    assert not _filter_matches("production-archive", "!archive")
