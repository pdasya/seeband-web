"""`POST /api/guess`: DPB neural or SPB numerical Seebeck start values.

No net that fits the data is a normal answer, not an error, so that a client can say why and keep
its current values. It keeps no state, and the examples are hand-rounded so that the contract does
not depend on the machine: `tests/test_guess.py` compares them with real results.
"""

from seeband_api.domains.guess.schemas import (
    RESPONSE_EXAMPLES,
    GuessFound,
    GuessNoNet,
    GuessNotFinite,
    GuessRequest,
    GuessResponse,
    GuessUnsupported,
    NumericalGuessFound,
)
from seeband_api.domains.guess.service import find_guess
from seeband_api.shared.calc_pool import CalcPoolDep
from seeband_api.shared.request_checks import MaxPointsDep
from seeband_api.shared.routing import api_router, service_busy, too_many_requests

router = api_router("guess")


@router.post(
    "/guess",
    response_model=GuessResponse,
    responses={
        200: {
            "content": {
                "application/json": {
                    "examples": {
                        name: {"value": example} for name, example in RESPONSE_EXAMPLES.items()
                    }
                }
            }
        },
        429: too_many_requests(("rate_limited", "client_calc_limit")),
        503: service_busy(),
    },
)
async def post_guess(
    body: GuessRequest, pool: CalcPoolDep, max_points: MaxPointsDep
) -> GuessFound | NumericalGuessFound | GuessUnsupported | GuessNoNet | GuessNotFinite:
    return await find_guess(body, pool, max_points)
