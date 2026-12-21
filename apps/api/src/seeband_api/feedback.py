"""`POST /api/feedback`: file a user's report as a public GitHub issue.

Everything in a report becomes public: its text, the sender's email, and each attached file,
including the app state, request log and console log the client attaches to every report. The
server keeps nothing: the report goes to GitHub and the request ends.

The issue comes first, then the files, then the issue's links to them. So a report that GitHub
takes is never lost for its files: if they fail, the issue says so, and the client is told.
"""

import asyncio
import base64
import binascii
import math
import re
import time
from collections import deque
from http import HTTPStatus
from typing import Annotated, Literal

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from seeband_api.feedback_github import (
    FeedbackDeliveryError,
    FeedbackFile,
    FeedbackSink,
    StoredFile,
)
from seeband_api.shared.errors import ApiError, ErrorDetail
from seeband_api.shared.routing import api_router, service_busy, too_many_requests
from seeband_api.shared.version import API_VERSION

router = api_router("feedback")

MAX_ATTACHMENTS = 8
MAX_ATTACHMENT_BYTES = 4_000_000
MAX_TOTAL_ATTACHMENT_BYTES = 6_000_000
# The body that holds the most attachments in base64, with room for the text, the JSON and a
# little over, so that a report just past the limit gets its own error. A request
# over it is refused before it is read.
MAX_FEEDBACK_BODY_BYTES = MAX_TOTAL_ATTACHMENT_BYTES * 4 // 3 + 1_000_000
FEEDBACK_LABEL = "feedback"
# All of one report's calls to GitHub, from the first to the last.
FEEDBACK_DEADLINE_S = 60.0
# Kinds of file a report may carry: data, logs and pictures, not archives or programs, as each
# file is published in the repository. A file with no extension must be UTF-8 text, as many
# measurement files are.
ALLOWED_EXTENSIONS = frozenset(
    {
        "txt",
        "csv",
        "tsv",
        "dat",
        "asc",
        "json",
        "har",
        "log",
        "md",
        "png",
        "jpg",
        "jpeg",
        "gif",
        "webp",
        "pdf",
    }
)

_KIND_TITLES = {"bug": "Bug", "idea": "Idea", "question": "Question"}
# Letters, digits, dot, dash and underscore; the rest of a file's name becomes a dash.
_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
# GitHub reads `@name` as a mention only after a space or punctuation, not inside an email.
_MENTION = re.compile(r"(?<![A-Za-z0-9_.+-])@(?=[A-Za-z0-9])")

SingleLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class FeedbackAttachment(BaseModel):
    """A file, base64-encoded. The server makes `name` safe for a path in the repository."""

    name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    # Bounded by the body limit; the route checks each file's size, to name the file it refuses.
    content_base64: str


class FeedbackRequest(BaseModel):
    kind: Literal["bug", "idea", "question"]
    title: SingleLine
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
    ]
    # So that the project can answer. Checked only for its form.
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254)]
    page: Annotated[str, StringConstraints(max_length=200)] | None = None
    app_version: Annotated[str, StringConstraints(max_length=40)] | None = None
    attachments: Annotated[list[FeedbackAttachment], Field(max_length=MAX_ATTACHMENTS)] = []

    @field_validator("title")
    @classmethod
    def _one_line(cls, title: str) -> str:
        return " ".join(title.split())

    @field_validator("email")
    @classmethod
    def _email_form(cls, email: str) -> str:
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is None:
            raise ValueError("Not an email address")
        return email


class FeedbackResponse(BaseModel):
    """The issue the report became."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "issue_number": 400,
                    "issue_url": "https://github.com/pdasya/seeband-web/issues/400",
                }
            ]
        }
    )

    issue_number: int
    issue_url: str
    # False if GitHub took the issue but not its files; the issue then says so.
    attachments_stored: bool = True


def _invalid(location: list[str | int], code: str, message: str) -> ApiError:
    return ApiError(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "invalid_feedback",
        "Invalid feedback",
        [ErrorDetail(location=location, code=code, message=message)],
    )


def _safe_names(names: list[str]) -> list[str]:
    """Names fit for a path in the repository, unique within a report."""
    taken: set[str] = set()
    safe = []
    for name in names:
        base = (
            _UNSAFE_NAME.sub("-", name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]).strip(".-") or "file"
        )
        base = base[:100]
        candidate, count = base, 1
        while candidate in taken:
            count += 1
            stem, dot, extension = base.rpartition(".")
            candidate = f"{stem}-{count}.{extension}" if dot and stem else f"{base}-{count}"
        taken.add(candidate)
        safe.append(candidate)
    return safe


def decode_attachments(attachments: list[FeedbackAttachment]) -> list[FeedbackFile]:
    files = []
    total = 0
    for index, attachment in enumerate(attachments):
        try:
            content = base64.b64decode(attachment.content_base64, validate=True)
        except binascii.Error as error:
            raise _invalid(
                ["body", "attachments", index], "not_base64", "Not valid base64"
            ) from error
        if len(content) > MAX_ATTACHMENT_BYTES:
            raise _invalid(
                ["body", "attachments", index],
                "attachment_too_large",
                f"A file can hold at most {MAX_ATTACHMENT_BYTES} bytes",
            )
        name = attachment.name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        stem, dot, extension = name.rpartition(".")
        if dot and stem:
            allowed = extension.lower() in ALLOWED_EXTENSIONS
        else:
            try:
                content.decode("utf-8")
                allowed = True
            except UnicodeDecodeError:
                allowed = False
        if not allowed:
            raise _invalid(
                ["body", "attachments", index],
                "attachment_type",
                "A file must be text, a table, a log, an image or a PDF",
            )
        total += len(content)
        files.append(content)
    if total > MAX_TOTAL_ATTACHMENT_BYTES:
        raise _invalid(
            ["body", "attachments"],
            "attachments_too_large",
            f"All files together can hold at most {MAX_TOTAL_ATTACHMENT_BYTES} bytes",
        )
    names = _safe_names([attachment.name for attachment in attachments])
    return [FeedbackFile(name, content) for name, content in zip(names, files, strict=True)]


def _quiet(text: str) -> str:
    """Text that mentions no one: `@name` would notify that GitHub user."""
    return _MENTION.sub("@​", text)


def _inline(text: str | None) -> str:
    """A short value as inline code, which shows it as written."""
    if not text:
        return "not given"
    return "`" + " ".join(text.replace("`", "'").split()) + "`"


def issue_title(request: FeedbackRequest) -> str:
    return _quiet(f"[Feedback] {_KIND_TITLES[request.kind]}: {request.title}")


ATTACHMENTS_PENDING = "Being stored."


def issue_body(request: FeedbackRequest, attachments: list[StoredFile] | str) -> str:
    """The issue's text. `attachments` is the stored files, or a note such as why they are missing.

    The sender's text comes last, under a fixed rule, so that it cannot pass for the server's own
    sections. The email is shown as code, so that it cannot form a link or an image.
    """
    lines = [
        "> Sent from the feedback panel of SeeBand Web. Everything below was written or attached "
        "by its sender and is public.",
        "",
        "## Sender's context",
        "",
        f"- Kind: {_KIND_TITLES[request.kind]}",
        f"- Page: {_inline(request.page)}",
        f"- App version: {_inline(request.app_version)}",
        f"- API version: `{API_VERSION}`",
        f"- Contact: {_inline(request.email)}",
        "",
        "## Attachments",
        "",
    ]
    if isinstance(attachments, str):
        lines.append(attachments)
    elif attachments:
        lines += [f"- [{file.name}]({file.url})" for file in attachments]
    else:
        lines.append("None.")
    lines += [
        "",
        "## Description, as the sender wrote it",
        "",
        "---",
        "",
        _quiet(request.description),
    ]
    return "\n".join(lines) + "\n"


class FeedbackGate:
    """Reports at once and in the last hour, for all clients together.

    Each report can open a public issue and add files to the repository, so a per-client rate is
    not enough: many addresses could still flood it. Per server process, like the other limits.
    """

    def __init__(self, max_in_flight: int, per_hour: int) -> None:
        self._max_in_flight = max_in_flight
        self._per_hour = per_hour
        self._in_flight = 0
        self._recent: deque[float] = deque()

    def enter(self) -> None:
        now = time.monotonic()
        while self._recent and now - self._recent[0] >= 3600:
            self._recent.popleft()
        if len(self._recent) >= self._per_hour:
            wait = math.ceil(3600 - (now - self._recent[0]))
            raise ApiError(
                HTTPStatus.TOO_MANY_REQUESTS,
                "rate_limited",
                "Too many feedback reports this hour",
                headers={"Retry-After": str(max(1, wait))},
            )
        if self._in_flight >= self._max_in_flight:
            raise ApiError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                "server_busy",
                "Too many feedback reports at once. Try again shortly.",
                headers={"Retry-After": "5"},
            )
        self._in_flight += 1
        self._recent.append(now)

    def leave(self) -> None:
        self._in_flight -= 1


def _sink(request: Request) -> FeedbackSink:
    sink: FeedbackSink | None = getattr(request.app.state, "feedback_sink", None)
    if sink is None:
        raise ApiError(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "feedback_unavailable",
            "This server does not take feedback",
        )
    return sink


@router.post(
    "/feedback",
    status_code=HTTPStatus.CREATED,
    responses={
        429: too_many_requests(),
        502: {"description": "GitHub did not take the report"},
        503: service_busy(("feedback_unavailable", "server_busy")),
    },
)
async def post_feedback(body: FeedbackRequest, request: Request) -> FeedbackResponse:
    sink = _sink(request)
    files = decode_attachments(body.attachments)
    gate: FeedbackGate = request.app.state.feedback_gate
    gate.enter()
    try:
        deadline = time.monotonic() + FEEDBACK_DEADLINE_S
        try:
            issue = await asyncio.to_thread(
                sink.create_issue,
                issue_title(body),
                issue_body(body, ATTACHMENTS_PENDING if files else []),
                [FEEDBACK_LABEL],
                deadline,
            )
        except FeedbackDeliveryError as error:
            raise ApiError(HTTPStatus.BAD_GATEWAY, "feedback_failed", str(error)) from error
        if not files:
            return FeedbackResponse(issue_number=issue.number, issue_url=issue.url)
        try:
            stored = await asyncio.to_thread(sink.store_files, files, deadline)
            await asyncio.to_thread(
                sink.update_issue, issue.number, issue_body(body, stored), deadline
            )
        except FeedbackDeliveryError as error:
            note = f"The files could not be stored ({error}). Ask the sender for them by email."
            try:
                # A little past the deadline, so that the issue does not stay "being stored".
                await asyncio.to_thread(
                    sink.update_issue, issue.number, issue_body(body, note), time.monotonic() + 10
                )
            except FeedbackDeliveryError:
                pass
            return FeedbackResponse(
                issue_number=issue.number, issue_url=issue.url, attachments_stored=False
            )
        return FeedbackResponse(issue_number=issue.number, issue_url=issue.url)
    finally:
        gate.leave()
