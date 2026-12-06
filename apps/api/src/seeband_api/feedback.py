"""`POST /api/feedback`: file a user's report as a public GitHub issue.

Everything in a report becomes public: its text, the email if given, and each attached file. The
client says so before sending and attaches app state, logs and files only on the user's explicit
choice. The server keeps nothing: the report goes to GitHub and the request ends.
"""

import asyncio
import base64
import binascii
import re
from http import HTTPStatus
from typing import Annotated, Literal

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from seeband_api.errors import ApiError, ErrorDetail
from seeband_api.feedback_github import (
    FeedbackDeliveryError,
    FeedbackFile,
    FeedbackSink,
    StoredFile,
)
from seeband_api.routing import api_router, too_many_requests
from seeband_api.version import API_VERSION

router = api_router("feedback")

MAX_ATTACHMENTS = 8
MAX_ATTACHMENT_BYTES = 4_000_000
MAX_TOTAL_ATTACHMENT_BYTES = 6_000_000
FEEDBACK_LABEL = "feedback"

_KIND_TITLES = {"bug": "Bug", "idea": "Idea", "question": "Question"}
# Letters, digits, dot, dash and underscore; the rest of a file's name becomes a dash.
_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
# GitHub reads `@name` as a mention only after a space or punctuation, not inside an email.
_MENTION = re.compile(r"(?<![A-Za-z0-9_.+-])@(?=[A-Za-z0-9])")

SingleLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class FeedbackAttachment(BaseModel):
    """A file, base64-encoded. The server makes `name` safe for a path in the repository."""

    name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    content_base64: Annotated[str, StringConstraints(max_length=MAX_ATTACHMENT_BYTES * 4 // 3 + 4)]


class FeedbackRequest(BaseModel):
    kind: Literal["bug", "idea", "question"]
    title: SingleLine
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
    ]
    # Public like the rest. Not checked beyond its form; a user may leave it out.
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254)] | None = None
    page: Annotated[str, StringConstraints(max_length=200)] | None = None
    app_version: Annotated[str, StringConstraints(max_length=40)] | None = None
    attachments: Annotated[list[FeedbackAttachment], Field(max_length=MAX_ATTACHMENTS)] = []

    @field_validator("title")
    @classmethod
    def _one_line(cls, title: str) -> str:
        return " ".join(title.split())

    @field_validator("email")
    @classmethod
    def _email_form(cls, email: str | None) -> str | None:
        if not email:
            return None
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


def issue_body(request: FeedbackRequest, stored: list[StoredFile]) -> str:
    lines = [
        "> Sent from the feedback panel of SeeBand Web. Everything below was written or attached "
        "by its sender and is public.",
        "",
        "## Description",
        "",
        _quiet(request.description),
        "",
        "## Sender's context",
        "",
        f"- Kind: {_KIND_TITLES[request.kind]}",
        f"- Page: {_inline(request.page)}",
        f"- App version: {_inline(request.app_version)}",
        f"- API version: `{API_VERSION}`",
        f"- Contact: {_quiet(request.email) if request.email else 'not given'}",
        "",
        "## Attachments",
        "",
    ]
    if stored:
        lines += [f"- [{file.name}]({file.url})" for file in stored]
    else:
        lines.append("None.")
    return "\n".join(lines) + "\n"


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
        503: {"description": "This server has no GitHub token for feedback"},
    },
)
async def post_feedback(body: FeedbackRequest, request: Request) -> FeedbackResponse:
    sink = _sink(request)
    files = decode_attachments(body.attachments)
    try:
        stored = await asyncio.to_thread(sink.store_files, files)
        issue = await asyncio.to_thread(
            sink.create_issue, issue_title(body), issue_body(body, stored), [FEEDBACK_LABEL]
        )
    except FeedbackDeliveryError as error:
        raise ApiError(HTTPStatus.BAD_GATEWAY, "feedback_failed", str(error)) from error
    return FeedbackResponse(issue_number=issue.number, issue_url=issue.url)
