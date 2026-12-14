from __future__ import annotations

from unittest.mock import Mock

import pytest
import requests

from gcscope.auth import AuthContext
from gcscope.gcs import GCSClient, _parse_time


def make_client() -> GCSClient:
    auth = AuthContext(credentials=Mock(), project="demo-project", account=None, source="test")
    return GCSClient(auth)


def response(payload: dict[str, object], *, status_error: Exception | None = None) -> Mock:
    result = Mock()
    result.json.return_value = payload
    if status_error:
        result.raise_for_status.side_effect = status_error
    return result


def test_get_pages_follows_page_tokens() -> None:
    client = make_client()
    client.session = Mock()
    client.session.get.side_effect = [
        response({"items": [{"name": "a"}], "nextPageToken": "next"}),
        response({"items": [{"name": "b"}]}),
    ]

    pages = client._get_pages("https://example.test", {"project": "demo"})

    assert [page["items"] for page in pages] == [[{"name": "a"}], [{"name": "b"}]]
    assert client.session.get.call_args_list[1].kwargs["params"]["pageToken"] == "next"
    assert client.session.get.call_args_list[0].kwargs["timeout"] == 20


def test_get_pages_propagates_http_errors() -> None:
    client = make_client()
    client.session = Mock()
    error = requests.HTTPError("forbidden")
    client.session.get.return_value = response({}, status_error=error)

    with pytest.raises(requests.HTTPError, match="forbidden"):
        client._get_pages("https://example.test", {})


def test_list_buckets_maps_and_sorts_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client()
    monkeypatch.setattr(
        client,
        "_get_pages",
        lambda *_: [
            {
                "items": [
                    {"name": "zeta", "storageClass": "NEARLINE", "updated": "2026-01-02T03:04:05Z"},
                    {"name": "Alpha", "storageClass": "STANDARD"},
                ]
            }
        ],
    )

    buckets = client.list_buckets()

    assert [bucket.name for bucket in buckets] == ["Alpha", "zeta"]
    assert buckets[0].kind == "bucket"
    assert buckets[1].updated is not None
    assert buckets[1].storage_class == "NEARLINE"


def test_list_projects_ignores_invalid_records(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client()
    monkeypatch.setattr(
        client,
        "_get_pages",
        lambda *_: [
            {
                "projects": [
                    {"projectId": "z-project", "name": "Zulu", "projectNumber": "2"},
                    {"projectId": "a-project", "name": "Alpha", "projectNumber": "1"},
                    {"name": "Missing ID"},
                ]
            }
        ],
    )

    projects = client.list_projects()

    assert [(project.project_id, project.name) for project in projects] == [
        ("a-project", "Alpha"),
        ("z-project", "Zulu"),
    ]


def test_list_projects_falls_back_to_gcloud(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client()
    monkeypatch.setattr(client, "_get_pages", lambda *_: [{"projects": []}])
    monkeypatch.setattr(
        client,
        "_list_projects_with_gcloud",
        lambda: [{"projectId": "gcloud-project", "name": "From gcloud"}],
    )

    projects = client.list_projects()

    assert len(projects) == 1
    assert projects[0].project_id == "gcloud-project"


def test_gcloud_project_listing_parses_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "gcscope.gcs.subprocess.run",
        Mock(
            return_value=Mock(stdout='[{"projectId":"one","name":"One"}]', stderr="", returncode=0)
        ),
    )

    assert GCSClient._list_projects_with_gcloud()[0]["projectId"] == "one"


def test_list_objects_combines_prefixes_and_objects(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client()
    captured: dict[str, object] = {}

    def pages(url: str, params: dict[str, object]) -> list[dict[str, object]]:
        captured.update({"url": url, "params": params})
        return [
            {
                "prefixes": ["images/2026/"],
                "items": [
                    {"name": "images/", "size": "0"},
                    {
                        "name": "images/logo.png",
                        "size": "1536",
                        "storageClass": "STANDARD",
                        "updated": "2026-01-02T03:04:05Z",
                    },
                ],
            }
        ]

    monkeypatch.setattr(client, "_get_pages", pages)
    entries = client.list_objects("bucket with spaces", "images/")

    assert "%20" in str(captured["url"])
    assert [entry.kind for entry in entries] == ["prefix", "object"]
    assert entries[1].name == "images/logo.png"
    assert entries[1].size == 1536


def test_parse_time() -> None:
    assert _parse_time(None) is None
    parsed = _parse_time("2026-01-02T03:04:05Z")
    assert parsed is not None
    assert parsed.utcoffset() is not None
