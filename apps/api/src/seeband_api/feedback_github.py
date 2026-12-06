"""Files a feedback report as a GitHub issue, with its attachments committed to a branch.

GitHub's API cannot attach a file to an issue. So the files of one report go into one commit on a
branch that holds nothing else, and the issue links to them at that commit.

The calls are blocking, so the route runs them in a thread. Every call of a report shares one
deadline, so that a slow GitHub cannot hold a report for minutes. Nothing here is logged but the
step and status of a failed call: a report's text and files are the user's.
"""

import base64
import json
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from http.client import HTTPException
from typing import Any, NoReturn, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

_LOGGER = logging.getLogger("seeband_api.feedback")
_API = "https://api.github.com"
# One call's longest wait, within the report's deadline.
_CALL_TIMEOUT_S = 20.0
# Another report may move the branch between reading and updating it.
_REF_ATTEMPTS = 3
_BRANCH_README = (
    "# Feedback attachments\n\n"
    "Files sent with feedback from SeeBand Web, one folder per report. Each report's issue links "
    "to its folder. This branch shares no history with `main`.\n"
)


class _NoRedirect(HTTPRedirectHandler):
    """A redirect, as for a renamed repository, would turn a POST into a GET: refuse it instead."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_OPENER = build_opener(_NoRedirect)


class FeedbackDeliveryError(Exception):
    """GitHub did not take the report. The message names the step, never the report's content."""


@dataclass(frozen=True)
class FeedbackFile:
    name: str
    content: bytes


@dataclass(frozen=True)
class FiledIssue:
    number: int
    url: str


@dataclass(frozen=True)
class StoredFile:
    name: str
    url: str


class FeedbackSink(Protocol):
    """Where feedback goes. The route takes any, so that tests need no GitHub.

    `deadline` is a `time.monotonic()` value; a call past it raises `FeedbackDeliveryError`.
    """

    def create_issue(
        self, title: str, body: str, labels: list[str], deadline: float
    ) -> FiledIssue: ...

    def store_files(self, files: list[FeedbackFile], deadline: float) -> list[StoredFile]: ...

    def update_issue(self, number: int, body: str, deadline: float) -> None: ...


def _fail(step: str, reason: str, status: int | None = None) -> NoReturn:
    fields: dict[str, Any] = {"step": step, "reason": reason}
    if status is not None:
        fields["status"] = status
    _LOGGER.warning("feedback_github_failed", extra={"fields": fields})
    raise FeedbackDeliveryError(f"{step}: {reason}")


class GitHubFeedbackSink:
    def __init__(self, token: str, repository: str, branch: str) -> None:
        self._token = token
        self._repository = repository
        self._branch = branch

    def _call(
        self,
        step: str,
        method: str,
        path: str,
        body: dict[str, Any] | None,
        deadline: float,
        *,
        allow: frozenset[int] = frozenset(),
    ) -> Any:
        """One call, as JSON. A status in `allow` returns None, for the caller to handle."""
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _fail(step, "the report took too long")
        data = None if body is None else json.dumps(body).encode()
        request = Request(  # noqa: S310 - the URL is always GitHub's API over HTTPS.
            f"{_API}/repos/{self._repository}{path}",
            data=data,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "seeband-web-feedback",
                **({} if data is None else {"Content-Type": "application/json"}),
            },
        )
        try:
            with _OPENER.open(request, timeout=min(_CALL_TIMEOUT_S, remaining)) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code in allow:
                return None
            _fail(step, f"GitHub answered {error.code}", error.code)
        except (URLError, TimeoutError, OSError):
            _fail(step, "GitHub could not be reached")
        except (ValueError, HTTPException):
            # Not JSON, or cut off: a proxy's page, or a connection that broke.
            _fail(step, "GitHub's answer could not be read")

    @staticmethod
    def _field(step: str, answer: Any, *keys: str) -> str:
        """A value from an answer, or a delivery error if GitHub answered in another shape."""
        value = answer
        try:
            for key in keys:
                value = value[key]
        except (KeyError, TypeError, IndexError):
            _fail(step, "GitHub's answer had an unexpected shape")
        return str(value)

    def _branch_head(self, deadline: float) -> str:
        """The branch's last commit, creating the branch without history if it is missing."""
        ref_path = f"/git/ref/heads/{quote(self._branch)}"
        ref = self._call("read_branch", "GET", ref_path, None, deadline, allow=frozenset({404}))
        if ref is not None:
            return self._field("read_branch", ref, "object", "sha")
        tree = self._call(
            "create_branch",
            "POST",
            "/git/trees",
            {
                "tree": [
                    {
                        "path": "README.md",
                        "mode": "100644",
                        "type": "blob",
                        "content": _BRANCH_README,
                    }
                ]
            },
            deadline,
        )
        commit = self._call(
            "create_branch",
            "POST",
            "/git/commits",
            {
                "message": "Start the feedback attachments branch",
                "tree": self._field("create_branch", tree, "sha"),
                "parents": [],
            },
            deadline,
        )
        created = self._call(
            "create_branch",
            "POST",
            "/git/refs",
            {
                "ref": f"refs/heads/{self._branch}",
                "sha": self._field("create_branch", commit, "sha"),
            },
            deadline,
            allow=frozenset({422}),
        )
        if created is None:
            # 422: another report created the branch first; build on its commit.
            ref = self._call("read_branch", "GET", ref_path, None, deadline)
            return self._field("read_branch", ref, "object", "sha")
        return self._field("create_branch", commit, "sha")

    def store_files(self, files: list[FeedbackFile], deadline: float) -> list[StoredFile]:
        if not files:
            return []
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        folder = f"feedback/{stamp}-{secrets.token_hex(4)}"
        blobs = [
            self._field(
                "upload_file",
                self._call(
                    "upload_file",
                    "POST",
                    "/git/blobs",
                    {"content": base64.b64encode(file.content).decode(), "encoding": "base64"},
                    deadline,
                ),
                "sha",
            )
            for file in files
        ]
        paths = [f"{folder}/{file.name}" for file in files]
        for attempt in range(_REF_ATTEMPTS):
            head = self._branch_head(deadline)
            base_tree = self._field(
                "read_branch",
                self._call("read_branch", "GET", f"/git/commits/{head}", None, deadline),
                "tree",
                "sha",
            )
            tree = self._call(
                "commit_files",
                "POST",
                "/git/trees",
                {
                    "base_tree": base_tree,
                    "tree": [
                        {"path": path, "mode": "100644", "type": "blob", "sha": sha}
                        for path, sha in zip(paths, blobs, strict=True)
                    ],
                },
                deadline,
            )
            commit = self._field(
                "commit_files",
                self._call(
                    "commit_files",
                    "POST",
                    "/git/commits",
                    {
                        "message": f"Feedback attachments {folder}",
                        "tree": self._field("commit_files", tree, "sha"),
                        "parents": [head],
                    },
                    deadline,
                ),
                "sha",
            )
            moved = self._call(
                "commit_files",
                "PATCH",
                f"/git/refs/heads/{quote(self._branch)}",
                {"sha": commit, "force": False},
                deadline,
                allow=frozenset({HTTPStatus.UNPROCESSABLE_ENTITY}),
            )
            if moved is None:
                # 422: the branch moved on; build the commit again on its new head, after a pause
                # that keeps two reports from colliding again at once.
                if attempt + 1 < _REF_ATTEMPTS:
                    time.sleep(0.2 + secrets.randbelow(300) / 1000)
                    continue
                _fail("commit_files", "the branch kept moving")
            return [
                StoredFile(
                    file.name,
                    f"https://github.com/{self._repository}/blob/{commit}/{quote(path)}",
                )
                for file, path in zip(files, paths, strict=True)
            ]
        _fail("commit_files", "the branch kept moving")  # pragma: no cover

    def create_issue(self, title: str, body: str, labels: list[str], deadline: float) -> FiledIssue:
        issue = self._call(
            "create_issue",
            "POST",
            "/issues",
            {"title": title, "body": body, "labels": labels},
            deadline,
        )
        number = self._field("create_issue", issue, "number")
        if not number.isdigit():
            _fail("create_issue", "GitHub's answer had an unexpected shape")
        return FiledIssue(number=int(number), url=self._field("create_issue", issue, "html_url"))

    def update_issue(self, number: int, body: str, deadline: float) -> None:
        self._call("link_files", "PATCH", f"/issues/{number}", {"body": body}, deadline)
