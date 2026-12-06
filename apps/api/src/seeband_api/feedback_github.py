"""Files a feedback report as a GitHub issue, with its attachments committed to a branch.

GitHub's API cannot attach a file to an issue. So the files of one report go into one commit on a
branch that holds nothing else, and the issue links to them at that commit.

The calls are blocking, so the route runs them in a thread. Nothing here is logged but the status
of a failed call: a report's text and files are the user's.
"""

import base64
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

_LOGGER = logging.getLogger("seeband_api.feedback")
_API = "https://api.github.com"
_TIMEOUT_S = 20.0
# Another report may move the branch between reading and updating it.
_REF_ATTEMPTS = 3
_BRANCH_README = (
    "# Feedback attachments\n\n"
    "Files sent with feedback from SeeBand Web, one folder per report. Each report's issue links "
    "to its folder. This branch shares no history with `main`.\n"
)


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
    """Where feedback goes. The route takes any, so that tests need no GitHub."""

    def store_files(self, files: list[FeedbackFile]) -> list[StoredFile]: ...

    def create_issue(self, title: str, body: str, labels: list[str]) -> FiledIssue: ...


class GitHubFeedbackSink:
    def __init__(self, token: str, repository: str, branch: str) -> None:
        self._token = token
        self._repository = repository
        self._branch = branch

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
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
        with urlopen(request, timeout=_TIMEOUT_S) as response:  # noqa: S310 - see above.
            return json.load(response)

    def _step(self, step: str, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        try:
            return self._call(method, path, body)
        except HTTPError as error:
            _LOGGER.warning(
                "feedback_github_failed", extra={"fields": {"step": step, "status": error.code}}
            )
            raise FeedbackDeliveryError(f"{step}: GitHub answered {error.code}") from error
        except (URLError, TimeoutError, OSError) as error:
            _LOGGER.warning("feedback_github_unreachable", extra={"fields": {"step": step}})
            raise FeedbackDeliveryError(f"{step}: GitHub could not be reached") from error

    def _branch_head(self) -> str:
        """The branch's last commit, creating the branch without history if it is missing."""
        try:
            ref = self._call("GET", f"/git/ref/heads/{quote(self._branch)}")
            return str(ref["object"]["sha"])
        except HTTPError as error:
            if error.code != HTTPStatus.NOT_FOUND:
                _LOGGER.warning(
                    "feedback_github_failed",
                    extra={"fields": {"step": "read_branch", "status": error.code}},
                )
                raise FeedbackDeliveryError(f"read_branch: GitHub answered {error.code}") from error
        except (URLError, TimeoutError, OSError) as error:
            raise FeedbackDeliveryError("read_branch: GitHub could not be reached") from error
        tree = self._step(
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
        )
        commit = self._step(
            "create_branch",
            "POST",
            "/git/commits",
            {
                "message": "Start the feedback attachments branch",
                "tree": tree["sha"],
                "parents": [],
            },
        )
        self._step(
            "create_branch",
            "POST",
            "/git/refs",
            {"ref": f"refs/heads/{self._branch}", "sha": commit["sha"]},
        )
        return str(commit["sha"])

    def store_files(self, files: list[FeedbackFile]) -> list[StoredFile]:
        if not files:
            return []
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        folder = f"feedback/{stamp}-{secrets.token_hex(4)}"
        blobs = [
            self._step(
                "upload_file",
                "POST",
                "/git/blobs",
                {"content": base64.b64encode(file.content).decode(), "encoding": "base64"},
            )["sha"]
            for file in files
        ]
        paths = [f"{folder}/{file.name}" for file in files]
        for attempt in range(_REF_ATTEMPTS):
            head = self._branch_head()
            base_tree = self._step("read_branch", "GET", f"/git/commits/{head}")["tree"]["sha"]
            tree = self._step(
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
            )
            commit = self._step(
                "commit_files",
                "POST",
                "/git/commits",
                {
                    "message": f"Feedback attachments {folder}",
                    "tree": tree["sha"],
                    "parents": [head],
                },
            )
            try:
                self._call(
                    "PATCH",
                    f"/git/refs/heads/{quote(self._branch)}",
                    {"sha": commit["sha"], "force": False},
                )
            except HTTPError as error:
                # 422: the branch moved on; build the commit again on its new head.
                if error.code == HTTPStatus.UNPROCESSABLE_ENTITY and attempt + 1 < _REF_ATTEMPTS:
                    continue
                raise FeedbackDeliveryError(
                    f"commit_files: GitHub answered {error.code}"
                ) from error
            except (URLError, TimeoutError, OSError) as error:
                raise FeedbackDeliveryError("commit_files: GitHub could not be reached") from error
            return [
                StoredFile(
                    file.name,
                    f"https://github.com/{self._repository}/blob/{commit['sha']}/{quote(path)}",
                )
                for file, path in zip(files, paths, strict=True)
            ]
        raise FeedbackDeliveryError("commit_files: the branch kept moving")  # pragma: no cover

    def create_issue(self, title: str, body: str, labels: list[str]) -> FiledIssue:
        issue = self._step(
            "create_issue", "POST", "/issues", {"title": title, "body": body, "labels": labels}
        )
        return FiledIssue(number=int(issue["number"]), url=str(issue["html_url"]))
