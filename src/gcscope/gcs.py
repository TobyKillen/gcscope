from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote

import requests
from google.auth.transport.requests import AuthorizedSession

from .auth import AuthContext
from .diagnostics import LOGGER_NAME

API = "https://storage.googleapis.com/storage/v1"
RESOURCE_MANAGER_API = "https://cloudresourcemanager.googleapis.com/v1"
logger = logging.getLogger(LOGGER_NAME + ".api")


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
        logger.info("event=client_created auth_source=%r", auth.source)

    def _get_pages(self, url: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        token: str | None = None
        while True:
            page_params = dict(params)
            if token:
                page_params["pageToken"] = token
            logger.debug("event=http_request method=GET url=%r page=%s", url, len(items) + 1)
            try:
                response = self.session.get(url, params=page_params, timeout=20)
                logger.info(
                    "event=http_response method=GET url=%r status=%s page=%s",
                    url,
                    response.status_code,
                    len(items) + 1,
                )
                response.raise_for_status()
            except requests.RequestException as exc:
                error_response = exc.response
                body = error_response.text[:1000] if error_response is not None else ""
                logger.error(
                    "event=http_error method=GET url=%r error_type=%s error=%r body=%r",
                    url,
                    type(exc).__name__,
                    str(exc),
                    body,
                )
                raise
            payload = response.json()
            items.append(payload)
            token = payload.get("nextPageToken")
            if not token:
                logger.info("event=http_pages_complete url=%r pages=%s", url, len(items))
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
        logger.info("event=project_discovery_start method=resource_manager")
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
            logger.warning("event=project_discovery_fallback reason=resource_manager_error")
        if not projects:
            logger.info("event=project_discovery_start method=gcloud")
            projects = self._list_projects_with_gcloud()
        if not projects and api_error is not None:
            raise api_error
        result = sorted(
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
        logger.info("event=project_discovery_complete count=%s", len(result))
        return result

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
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.returncode:
                logger.error(
                    "event=gcloud_projects_failed returncode=%s stderr=%r",
                    result.returncode,
                    result.stderr.strip()[:1000],
                )
                return []
            payload = json.loads(result.stdout)
        except (FileNotFoundError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            logger.error(
                "event=gcloud_projects_failed error_type=%s error=%r",
                type(exc).__name__,
                str(exc),
            )
            return []
        projects = payload if isinstance(payload, list) else []
        logger.info("event=gcloud_projects_complete count=%s", len(projects))
        return projects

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
