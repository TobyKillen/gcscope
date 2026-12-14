from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote

import requests
from google.auth.transport.requests import AuthorizedSession

from .auth import AuthContext

API = "https://storage.googleapis.com/storage/v1"
RESOURCE_MANAGER_API = "https://cloudresourcemanager.googleapis.com/v1"


@dataclass(frozen=True)
class Entry:
    name: str
    kind: str
    size: int | None = None
    updated: datetime | None = None
    storage_class: str = ""


@dataclass(frozen=True)
class Project:
    project_id: str
    name: str
    number: str = ""


class GCSClient:
    def __init__(self, auth: AuthContext) -> None:
        self.auth = auth
        self.session: requests.Session = AuthorizedSession(auth.credentials)  # type: ignore[no-untyped-call]

    def _get_pages(self, url: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        token: str | None = None
        while True:
            page_params = dict(params)
            if token:
                page_params["pageToken"] = token
            response = self.session.get(url, params=page_params, timeout=20)
            response.raise_for_status()
            payload = response.json()
            items.append(payload)
            token = payload.get("nextPageToken")
            if not token:
                return items

    def list_buckets(self) -> list[Entry]:
        pages = self._get_pages(f"{API}/b", {"project": self.auth.project})
        buckets = [item for page in pages for item in page.get("items", [])]
        return [
            Entry(
                name=item["name"],
                kind="bucket",
                updated=_parse_time(item.get("updated")),
                storage_class=item.get("storageClass", ""),
            )
            for item in sorted(buckets, key=lambda value: value["name"].lower())
        ]

    def list_projects(self) -> list[Project]:
        api_error: requests.RequestException | None = None
        try:
            pages = self._get_pages(
                f"{RESOURCE_MANAGER_API}/projects",
                {"filter": "lifecycleState:ACTIVE", "pageSize": 200},
            )
            projects = [item for page in pages for item in page.get("projects", [])]
        except requests.RequestException as exc:
            api_error = exc
            projects = []
        if not projects:
            projects = self._list_projects_with_gcloud()
        if not projects and api_error is not None:
            raise api_error
        return sorted(
            [
                Project(
                    project_id=item["projectId"],
                    name=item.get("name", item["projectId"]),
                    number=item.get("projectNumber", ""),
                )
                for item in projects
                if item.get("projectId")
            ],
            key=lambda project: (project.name.casefold(), project.project_id.casefold()),
        )

    @staticmethod
    def _list_projects_with_gcloud() -> list[dict[str, Any]]:
        try:
            result = subprocess.run(
                [
                    "gcloud",
                    "projects",
                    "list",
                    "--filter=lifecycleState:ACTIVE",
                    "--format=json(projectId,name,projectNumber)",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
            payload = json.loads(result.stdout)
        except (FileNotFoundError, subprocess.SubprocessError, json.JSONDecodeError):
            return []
        return payload if isinstance(payload, list) else []

    def list_objects(self, bucket: str, prefix: str = "") -> list[Entry]:
        pages = self._get_pages(
            f"{API}/b/{quote(bucket, safe='')}/o",
            {
                "delimiter": "/",
                "prefix": prefix,
                "fields": "items(name,size,updated,storageClass),prefixes,nextPageToken",
            },
        )
        prefixes = {value for page in pages for value in page.get("prefixes", [])}
        objects = [item for page in pages for item in page.get("items", [])]
        entries = [Entry(name=value, kind="prefix") for value in prefixes]
        entries.extend(
            Entry(
                name=item["name"],
                kind="object",
                size=int(item.get("size", 0)),
                updated=_parse_time(item.get("updated")),
                storage_class=item.get("storageClass", ""),
            )
            for item in objects
            if item.get("name") != prefix
        )
        return sorted(entries, key=lambda entry: (entry.kind == "object", entry.name.lower()))


def _parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None
