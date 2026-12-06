import base64
import io
import json
from collections.abc import Iterator
from typing import Any
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient
from seeband_api import feedback_github
from seeband_api.feedback_github import (
    FeedbackDeliveryError,
    FeedbackFile,
    FiledIssue,
    GitHubFeedbackSink,
    StoredFile,
)
from seeband_api.main import create_app
from seeband_api.settings import Settings


class FakeSink:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.files: list[FeedbackFile] = []
        self.issues: list[tuple[str, str, list[str]]] = []

    def store_files(self, files: list[FeedbackFile]) -> list[StoredFile]:
        self.files += files
        return [StoredFile(file.name, f"https://example.test/{file.name}") for file in files]

    def create_issue(self, title: str, body: str, labels: list[str]) -> FiledIssue:
        if self.fail:
            raise FeedbackDeliveryError("create_issue: GitHub answered 502")
        self.issues.append((title, body, labels))
        return FiledIssue(7, "https://github.com/pdasya/seeband-web/issues/7")


@pytest.fixture
def sink() -> FakeSink:
    return FakeSink()


@pytest.fixture
def client(sink: FakeSink) -> Iterator[TestClient]:
    app = create_app()
    with TestClient(app) as test_client:
        app.state.feedback_sink = sink
        yield test_client


def encoded(content: bytes) -> str:
    return base64.b64encode(content).decode()


REPORT: dict[str, Any] = {
    "kind": "bug",
    "title": "  Fit   stops\nat 300 K ",
    "description": "The fit stops. cc @someone",
    "email": "user@example.org",
    "page": "/fit",
    "app_version": "0.1.0",
}


def test_it_files_an_issue_with_links_to_the_files(client: TestClient, sink: FakeSink) -> None:
    response = client.post(
        "/api/feedback",
        json=REPORT
        | {
            "attachments": [
                {"name": "../data/S T.txt", "content_base64": encoded(b"300 1e-4")},
                {"name": "S T.txt", "content_base64": encoded(b"again")},
            ],
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "issue_number": 7,
        "issue_url": "https://github.com/pdasya/seeband-web/issues/7",
    }
    assert [(file.name, file.content) for file in sink.files] == [
        ("S-T.txt", b"300 1e-4"),
        ("S-T-2.txt", b"again"),
    ]
    [(title, body, labels)] = sink.issues
    assert title == "[Feedback] Bug: Fit stops at 300 K"
    assert labels == ["feedback"]
    assert "@​someone" in body and "@someone" not in body
    assert "- Page: `/fit`" in body
    assert "- Contact: user@​example.org" not in body  # not a mention: no letter after @? it is
    assert "user@example.org" in body or "user@​example.org" in body
    assert "- [S-T.txt](https://example.test/S-T.txt)" in body


def test_without_attachments_it_says_none(client: TestClient, sink: FakeSink) -> None:
    assert client.post("/api/feedback", json=REPORT).status_code == 201
    assert sink.files == []
    assert "## Attachments\n\nNone." in sink.issues[0][1]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"attachments": [{"name": "a", "content_base64": "not base64!"}]}, "not_base64"),
        (
            {"attachments": [{"name": "a", "content_base64": encoded(b"x" * 3_100_000)}] * 2},
            "attachments_too_large",
        ),
    ],
)
def test_it_refuses_bad_attachments(client: TestClient, change: dict[str, Any], code: str) -> None:
    response = client.post("/api/feedback", json=REPORT | change)

    assert response.status_code == 422
    assert response.json()["details"][0]["code"] == code


@pytest.mark.parametrize(
    "change",
    [{"title": " "}, {"description": ""}, {"kind": "praise"}, {"email": "nobody"}, {"email": ""}],
)
def test_it_refuses_an_incomplete_report(client: TestClient, change: dict[str, Any]) -> None:
    assert client.post("/api/feedback", json=REPORT | change).status_code == 422


def test_it_needs_an_email(client: TestClient) -> None:
    report = {name: value for name, value in REPORT.items() if name != "email"}

    assert client.post("/api/feedback", json=report).status_code == 422


def test_a_github_failure_is_a_502(client: TestClient, sink: FakeSink) -> None:
    sink.fail = True
    response = client.post("/api/feedback", json=REPORT)

    assert response.status_code == 502
    assert response.json()["code"] == "feedback_failed"


def test_without_a_token_the_server_takes_no_feedback() -> None:
    with TestClient(create_app(Settings())) as test_client:
        response = test_client.post("/api/feedback", json=REPORT)

    assert response.status_code == 503
    assert response.json()["code"] == "feedback_unavailable"


def test_a_token_makes_a_github_sink() -> None:
    app = create_app(Settings(feedback_github_token="t"))  # type: ignore[arg-type]

    assert isinstance(app.state.feedback_sink, GitHubFeedbackSink)


class FakeGitHub:
    """Answers the calls of `GitHubFeedbackSink` as GitHub would, and records them."""

    def __init__(self, branch_exists: bool, moves: int = 0) -> None:
        self.branch_exists = branch_exists
        self.moves = moves
        self.calls: list[tuple[str, str, Any]] = []

    def __call__(self, request: Any, timeout: float) -> io.BytesIO:
        url = request.full_url.removeprefix("https://api.github.com/repos/owner/repo")
        body = None if request.data is None else json.loads(request.data)
        self.calls.append((request.get_method(), url, body))
        assert request.headers["Authorization"] == "Bearer secret"
        answer: dict[str, Any]
        if url == "/git/ref/heads/feedback-attachments":
            if not self.branch_exists:
                raise HTTPError(request.full_url, 404, "Not Found", {}, None)  # type: ignore[arg-type]
            answer = {"object": {"sha": "head"}}
        elif url == "/git/blobs":
            answer = {"sha": f"blob{len(self.calls)}"}
        elif url.startswith("/git/commits/"):
            answer = {"tree": {"sha": "base-tree"}}
        elif url == "/git/trees":
            answer = {"sha": "tree"}
        elif url == "/git/commits":
            answer = {"sha": "commit"}
        elif url == "/git/refs":
            self.branch_exists = True
            answer = {}
        elif url == "/git/refs/heads/feedback-attachments":
            if self.moves:
                self.moves -= 1
                raise HTTPError(request.full_url, 422, "Unprocessable", {}, None)  # type: ignore[arg-type]
            answer = {}
        elif url == "/issues":
            answer = {"number": 9, "html_url": "https://github.com/owner/repo/issues/9"}
        else:
            raise AssertionError(url)
        return io.BytesIO(json.dumps(answer).encode())


@pytest.mark.parametrize("branch_exists", [True, False])
def test_the_files_of_a_report_go_in_one_commit(
    monkeypatch: pytest.MonkeyPatch, branch_exists: bool
) -> None:
    github = FakeGitHub(branch_exists, moves=1)
    monkeypatch.setattr(feedback_github, "urlopen", github)
    sink = GitHubFeedbackSink("secret", "owner/repo", "feedback-attachments")

    stored = sink.store_files([FeedbackFile("a.txt", b"1"), FeedbackFile("b.har", b"{}")])

    assert [file.name for file in stored] == ["a.txt", "b.har"]
    assert all(
        file.url.startswith("https://github.com/owner/repo/blob/commit/feedback/")
        for file in stored
    )
    updates = [call for call in github.calls if call[0] == "PATCH"]
    assert len(updates) == 2 and updates[-1][2] == {"sha": "commit", "force": False}
    if not branch_exists:
        orphan = next(call for call in github.calls if call[1] == "/git/commits")
        assert orphan[2]["parents"] == []
    assert sink.create_issue("t", "b", ["feedback"]) == FiledIssue(
        9, "https://github.com/owner/repo/issues/9"
    )


def test_a_github_error_names_the_step_only(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: Any, timeout: float) -> io.BytesIO:
        raise HTTPError(request.full_url, 403, "Forbidden", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(feedback_github, "urlopen", refuse)
    sink = GitHubFeedbackSink("secret", "owner/repo", "feedback-attachments")

    with pytest.raises(FeedbackDeliveryError, match="^create_issue: GitHub answered 403$"):
        sink.create_issue("private title", "private body", [])
