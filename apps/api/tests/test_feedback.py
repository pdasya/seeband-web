import base64
import io
import json
import time
from collections.abc import Iterator
from http.client import IncompleteRead
from typing import Any
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_api.app.settings import Settings
from seeband_api.domains.feedback import github as feedback_github
from seeband_api.domains.feedback.github import (
    FeedbackDeliveryError,
    FeedbackFile,
    FiledIssue,
    GitHubFeedbackSink,
    StoredFile,
)
from seeband_api.domains.feedback.service import FeedbackGate


class FakeSink:
    def __init__(self) -> None:
        self.fail_issue = False
        self.fail_files = False
        self.files: list[FeedbackFile] = []
        self.issues: list[tuple[str, str, list[str]]] = []
        self.updates: list[tuple[int, str]] = []

    def create_issue(self, title: str, body: str, labels: list[str], deadline: float) -> FiledIssue:
        assert deadline > time.monotonic()
        if self.fail_issue:
            raise FeedbackDeliveryError("create_issue: GitHub answered 502")
        self.issues.append((title, body, labels))
        return FiledIssue(7, "https://github.com/pdasya/seeband-web/issues/7")

    def store_files(self, files: list[FeedbackFile], deadline: float) -> list[StoredFile]:
        if self.fail_files:
            raise FeedbackDeliveryError("commit_files: GitHub answered 500")
        self.files += files
        return [StoredFile(file.name, f"https://example.test/{file.name}") for file in files]

    def update_issue(self, number: int, body: str, deadline: float) -> None:
        self.updates.append((number, body))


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


def test_it_files_the_issue_then_links_the_files(client: TestClient, sink: FakeSink) -> None:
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
        "attachments_stored": True,
    }
    assert [(file.name, file.content) for file in sink.files] == [
        ("S-T.txt", b"300 1e-4"),
        ("S-T-2.txt", b"again"),
    ]
    [(title, first, labels)] = sink.issues
    assert title == "[Feedback] Bug: Fit stops at 300 K"
    assert labels == ["feedback"]
    assert "## Attachments\n\nBeing stored." in first
    [(number, body)] = sink.updates
    assert number == 7
    assert "@​someone" in body and "@someone" not in body
    assert "- Page: `/fit`" in body
    assert "- Contact: `user@example.org`" in body
    assert "- [S-T.txt](https://example.test/S-T.txt)" in body
    # The sender's text comes last, so it cannot pass for the server's sections.
    assert body.index("## Attachments") < body.index("The fit stops.")


def test_without_attachments_it_says_none_and_needs_no_update(
    client: TestClient, sink: FakeSink
) -> None:
    assert client.post("/api/feedback", json=REPORT).status_code == 201
    assert sink.files == [] and sink.updates == []
    assert "## Attachments\n\nNone." in sink.issues[0][1]


def test_an_email_cannot_form_a_link(client: TestClient, sink: FakeSink) -> None:
    email = "[click](https://evil.example)@x.y"

    assert client.post("/api/feedback", json=REPORT | {"email": email}).status_code == 201
    assert f"- Contact: `{email}`" in sink.issues[0][1]


def test_files_that_fail_leave_the_issue_and_say_so(client: TestClient, sink: FakeSink) -> None:
    sink.fail_files = True
    response = client.post(
        "/api/feedback",
        json=REPORT | {"attachments": [{"name": "a.txt", "content_base64": encoded(b"1")}]},
    )

    assert response.status_code == 201
    assert response.json()["attachments_stored"] is False
    [(_, body)] = sink.updates
    assert "The files could not be stored (commit_files: GitHub answered 500)" in body


@pytest.mark.parametrize(
    ("attachments", "code"),
    [
        ([{"name": "a.txt", "content_base64": "not base64!"}], "not_base64"),
        ([{"name": "a.txt", "content_base64": encoded(b"x" * 4_000_001)}], "attachment_too_large"),
        (
            [{"name": "a.txt", "content_base64": encoded(b"x" * 3_100_000)}] * 2,
            "attachments_too_large",
        ),
        ([{"name": "tool.exe", "content_base64": encoded(b"MZ")}], "attachment_type"),
        ([{"name": "data", "content_base64": encoded(b"\xff\xfe\x00")}], "attachment_type"),
    ],
)
def test_it_refuses_bad_attachments(
    client: TestClient, attachments: list[dict[str, str]], code: str
) -> None:
    response = client.post("/api/feedback", json=REPORT | {"attachments": attachments})

    assert response.status_code == 422
    assert response.json()["details"][0]["code"] == code


def test_eight_files_of_six_mb_in_all_pass(client: TestClient, sink: FakeSink) -> None:
    attachments = [
        {"name": f"{index}.png", "content_base64": encoded(b"x" * 750_000)} for index in range(8)
    ]

    assert (
        client.post("/api/feedback", json=REPORT | {"attachments": attachments}).status_code == 201
    )
    assert len(sink.files) == 8


def test_a_text_file_without_extension_passes(client: TestClient, sink: FakeSink) -> None:
    attachments = [{"name": "seebeck", "content_base64": encoded(b"300\t1e-4\n")}]

    assert (
        client.post("/api/feedback", json=REPORT | {"attachments": attachments}).status_code == 201
    )


@pytest.mark.parametrize(
    "change",
    [
        {"title": " "},
        {"description": ""},
        {"kind": "praise"},
        {"email": "nobody"},
        {"email": ""},
    ],
)
def test_it_refuses_an_incomplete_report(client: TestClient, change: dict[str, Any]) -> None:
    assert client.post("/api/feedback", json=REPORT | change).status_code == 422


def test_it_needs_an_email(client: TestClient) -> None:
    report = {name: value for name, value in REPORT.items() if name != "email"}

    assert client.post("/api/feedback", json=report).status_code == 422


def test_a_github_failure_on_the_issue_is_a_502(client: TestClient, sink: FakeSink) -> None:
    sink.fail_issue = True
    response = client.post("/api/feedback", json=REPORT)

    assert response.status_code == 502
    assert response.json()["code"] == "feedback_failed"


def test_reports_for_all_clients_are_capped() -> None:
    gate = FeedbackGate(max_in_flight=1, per_hour=2)

    gate.enter()
    with pytest.raises(Exception) as busy:
        gate.enter()
    assert busy.value.code == "server_busy"  # type: ignore[attr-defined]
    gate.leave()
    gate.enter()
    gate.leave()
    with pytest.raises(Exception) as hourly:
        gate.enter()
    assert hourly.value.code == "rate_limited"  # type: ignore[attr-defined]
    assert int(hourly.value.headers["Retry-After"]) > 3500  # type: ignore[attr-defined]


def test_a_full_hour_answers_429(sink: FakeSink) -> None:
    app = create_app(Settings(feedback_per_hour=1))
    with TestClient(app) as test_client:
        app.state.feedback_sink = sink
        assert test_client.post("/api/feedback", json=REPORT).status_code == 201
        response = test_client.post("/api/feedback", json=REPORT)

    assert response.status_code == 429
    assert "Retry-After" in response.headers


def test_without_a_token_the_server_takes_no_feedback() -> None:
    with TestClient(create_app(Settings())) as test_client:
        response = test_client.post("/api/feedback", json=REPORT)

    assert response.status_code == 503
    assert response.json()["code"] == "feedback_unavailable"


def test_a_token_makes_a_github_sink() -> None:
    app = create_app(Settings(feedback_github_token="t"))  # type: ignore[arg-type]

    assert isinstance(app.state.feedback_sink, GitHubFeedbackSink)


def test_a_body_over_the_attachments_limit_is_refused_before_it_is_read(client: TestClient) -> None:
    attachments = [{"name": "a.png", "content_base64": "A" * 9_100_000}]

    response = client.post("/api/feedback", json=REPORT | {"attachments": attachments})

    assert response.status_code == 413


def http_error(request: Any, code: int) -> HTTPError:
    return HTTPError(request.full_url, code, "error", {}, None)  # type: ignore[arg-type]


class FakeGitHub:
    """Answers the calls of `GitHubFeedbackSink` as GitHub would, and records them."""

    def __init__(self, branch_exists: bool, moves: int = 0, raced: bool = False) -> None:
        self.branch_exists = branch_exists
        self.moves = moves
        self.raced = raced
        self.calls: list[tuple[str, str, Any]] = []

    def open(self, request: Any, timeout: float) -> io.BytesIO:
        assert 0 < timeout <= 20
        url = request.full_url.removeprefix("https://api.github.com/repos/owner/repo")
        body = None if request.data is None else json.loads(request.data)
        self.calls.append((request.get_method(), url, body))
        assert request.headers["Authorization"] == "Bearer secret"
        answer: Any
        if url == "/git/ref/heads/feedback-attachments":
            if not self.branch_exists:
                raise http_error(request, 404)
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
            if self.raced:
                raise http_error(request, 422)
            answer = {}
        elif url == "/git/refs/heads/feedback-attachments":
            if self.moves:
                self.moves -= 1
                raise http_error(request, 422)
            answer = {}
        elif url == "/issues":
            answer = {"number": 9, "html_url": "https://github.com/owner/repo/issues/9"}
        elif url == "/issues/9":
            answer = {}
        else:
            raise AssertionError(url)
        return io.BytesIO(json.dumps(answer).encode())


def far() -> float:
    return time.monotonic() + 60


@pytest.mark.parametrize(("branch_exists", "raced"), [(True, False), (False, False), (False, True)])
def test_the_files_of_a_report_go_in_one_commit(
    monkeypatch: pytest.MonkeyPatch, branch_exists: bool, raced: bool
) -> None:
    github = FakeGitHub(branch_exists, moves=1, raced=raced)
    monkeypatch.setattr(feedback_github, "_OPENER", github)
    monkeypatch.setattr(feedback_github.time, "sleep", lambda _: None)
    sink = GitHubFeedbackSink("secret", "owner/repo", "feedback-attachments")

    stored = sink.store_files([FeedbackFile("a.txt", b"1"), FeedbackFile("b.har", b"{}")], far())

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
    assert sink.create_issue("t", "b", ["feedback"], far()) == FiledIssue(
        9, "https://github.com/owner/repo/issues/9"
    )
    sink.update_issue(9, "new body", far())
    assert github.calls[-1] == ("PATCH", "/issues/9", {"body": "new body"})


def test_a_branch_that_keeps_moving_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(feedback_github, "_OPENER", FakeGitHub(True, moves=5))
    monkeypatch.setattr(feedback_github.time, "sleep", lambda _: None)
    sink = GitHubFeedbackSink("secret", "owner/repo", "feedback-attachments")

    with pytest.raises(FeedbackDeliveryError, match="^commit_files: the branch kept moving$"):
        sink.store_files([FeedbackFile("a.txt", b"1")], far())


class Answering:
    def __init__(self, answer: Any) -> None:
        self.answer = answer

    def open(self, request: Any, timeout: float) -> Any:
        if isinstance(self.answer, BaseException):
            raise self.answer
        if callable(self.answer):
            return self.answer(request)
        return io.BytesIO(self.answer)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (b"<html>proxy</html>", "GitHub's answer could not be read"),
        (IncompleteRead(b"{"), "GitHub's answer could not be read"),
        (b'{"no_number": 1}', "GitHub's answer had an unexpected shape"),
        (b"[]", "GitHub's answer had an unexpected shape"),
        (lambda request: (_ for _ in ()).throw(http_error(request, 403)), "GitHub answered 403"),
        (TimeoutError(), "GitHub could not be reached"),
    ],
)
def test_every_failure_of_github_is_a_delivery_error(
    monkeypatch: pytest.MonkeyPatch, answer: Any, reason: str
) -> None:
    monkeypatch.setattr(feedback_github, "_OPENER", Answering(answer))
    sink = GitHubFeedbackSink("secret", "owner/repo", "feedback-attachments")

    with pytest.raises(FeedbackDeliveryError, match=f"^create_issue: {reason}$"):
        sink.create_issue("private title", "private body", [], far())


def test_a_call_past_the_deadline_is_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    github = FakeGitHub(True)
    monkeypatch.setattr(feedback_github, "_OPENER", github)
    sink = GitHubFeedbackSink("secret", "owner/repo", "feedback-attachments")

    with pytest.raises(FeedbackDeliveryError, match="^create_issue: the report took too long$"):
        sink.create_issue("t", "b", [], time.monotonic() - 1)
    assert github.calls == []
