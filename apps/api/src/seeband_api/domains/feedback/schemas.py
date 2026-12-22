"""Request and response models of `POST /api/feedback`."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

MAX_ATTACHMENTS = 8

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
