"""`POST /api/feedback`: file a user's report as a public GitHub issue.

Everything in a report becomes public: its text, the sender's email, and each attached file,
including the app state, request log and console log the client attaches to every report. The
server keeps nothing: the report goes to GitHub and the request ends.

The issue comes first, then the files, then the issue's links to them. So a report that GitHub
takes is never lost for its files: if they fail, the issue says so, and the client is told.
"""

from http import HTTPStatus

from fastapi import Request

from seeband_api.domains.feedback.github import FeedbackSink
from seeband_api.domains.feedback.schemas import FeedbackRequest, FeedbackResponse
from seeband_api.domains.feedback.service import send_report
from seeband_api.shared.errors import ApiError
from seeband_api.shared.routing import api_router, service_busy, too_many_requests

router = api_router("feedback")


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
    return await send_report(body, _sink(request), request.app.state.feedback_gate)
