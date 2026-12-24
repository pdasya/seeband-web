"""Settings read from the environment, with the prefix SEEBAND_API_."""

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from seeband_api.shared.request_checks import MAX_LISTED_POINTS

# What a body of numbers needs for each point a setting allows: 3 quantities, 2 lists of a point,
# and a value in up to 24 characters with its comma. A request's other fields fit in the margin.
_BYTES_PER_POINT = 3 * 2 * 25
_BODY_MARGIN_BYTES = 64_000
DEFAULT_JSON_BODY_BYTES = 1_000_000


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SEEBAND_API_", frozen=True)

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    calc_workers: int = Field(default=2, ge=1)
    # How long a calculation, a parse or a guess can run once a worker has it.
    calc_timeout_s: float = Field(default=30.0, gt=0)
    # Jobs that wait for a worker, beyond one for each, and how long one may wait. Past either, a
    # fast 503 with Retry-After, rather than a 504 after the run's whole time.
    calc_max_waiting: int = Field(default=8, ge=0)
    calc_wait_timeout_s: float = Field(default=10.0, gt=0)
    # Jobs of one client at once, waiting or running, counted before their body is read. The page
    # asks for a few curves at once.
    calc_max_per_client: int = Field(default=4, ge=1)
    # Jobs of one client running at once. Unset, one fewer than the workers, so that a client
    # sending heavy jobs without pause always leaves a worker for others.
    calc_max_running_per_client: int | None = Field(default=None, ge=1)
    # How long a request's body may take to arrive in all, and how long it may pause, so that
    # half-sent bodies do not hold the server while a slow but steady upload gets through. They end
    # before a route runs, so they do not limit a fit's stream.
    body_timeout_s: float = Field(default=60.0, gt=0)
    body_idle_timeout_s: float = Field(default=10.0, gt=0)
    # Requests at once, past which a fast 503 `server_busy` with Retry-After. Health is never
    # refused.
    max_concurrent_requests: int = Field(default=100, ge=1)
    # Uvicorn's own cap on connections and requests, a backstop well above the one before, as its
    # 503 is plain text and refuses health too. `python -m seeband_api` only.
    limit_concurrency: int = Field(default=1000, ge=1)
    # The planned machine has 2 vCPUs.
    fit_max_running: int = Field(default=2, ge=1)
    fit_max_waiting: int = Field(default=4, ge=0)
    # Verified stages include independent derivative and final-vector audits. Above what
    # fit-engine-v1 may take at its largest budget (`LONGEST_ENGINE_FIT_S`), so that a budget cut
    # ends as `budget_reached` with its best point, not as `fit_timeout`.
    fit_timeout_s: float = Field(default=300.0, gt=0)
    fit_max_per_client: int = Field(default=2, ge=1)
    # Fits of one client running at once. Unset, one fewer than `fit_max_running`, so that a
    # client with two fits leaves a slot to another client's waiting fit.
    fit_max_running_per_client: int | None = Field(default=None, ge=1)
    # A file's text is limited to 2000000 characters, which UTF-8 holds in at most 8 MB. This is
    # the limit of `POST /api/parse` and of any route not in `max_json_body_bytes`.
    max_body_bytes: int = Field(default=10_000_000, ge=1)
    # Calc, fit, guess and band-diagram hold numbers, not a file: 3 quantities of 2000 points, each
    # value in up to 24 characters, take about 300 KB. A larger body is refused before it is read.
    # Unset, it is 1 MB, or what `max_points` needs if more. Set lower, the server warns at start.
    max_json_body_bytes: int | None = Field(default=None, ge=1)
    # Bound input size independently of the configurable fit deadline. It cannot pass the most
    # values a request's list can hold.
    max_points: int = Field(default=2000, ge=1, le=MAX_LISTED_POINTS)
    # Per client. A slider sends many cheap curves; verified fits can take minutes.
    calc_per_minute: int = Field(default=600, ge=1)
    band_diagram_per_minute: int = Field(default=600, ge=1)
    parse_per_minute: int = Field(default=60, ge=1)
    guess_per_minute: int = Field(default=60, ge=1)
    fit_per_minute: int = Field(default=30, ge=1)
    feedback_per_minute: int = Field(default=3, ge=1)
    # For all clients together: each report can open a public issue and add files to the
    # repository, so many addresses must not flood it.
    feedback_per_hour: int = Field(default=30, ge=1)
    feedback_max_in_flight: int = Field(default=2, ge=1)
    # Feedback becomes an issue in this repository, and its files a commit on this branch. Without
    # a token the server takes no feedback. A fine-grained token needs Issues and Contents, read
    # and write, on this repository only.
    feedback_github_token: SecretStr | None = None
    feedback_repository: str = Field(default="pdasya/seeband-web", pattern=r"^[\w.-]+/[\w.-]+$")
    feedback_branch: str = Field(default="feedback-attachments", pattern=r"^[\w.-]+(/[\w.-]+)*$")
    # Addresses whose `X-Forwarded-For` the server believes. `python -m seeband_api` only.
    trusted_proxies: str = "127.0.0.1,::1"

    @property
    def json_body_bytes(self) -> int:
        """The body limit of calc, fit, guess and band-diagram: as set, or what points need."""
        if self.max_json_body_bytes is not None:
            return self.max_json_body_bytes
        return max(DEFAULT_JSON_BODY_BYTES, self.json_body_bytes_needed)

    @property
    def json_body_bytes_needed(self) -> int:
        """What a body of `max_points` for each quantity can take. A smaller limit set by hand
        refuses some fits within `max_points` with a 413, before their clearer `too_many_points`."""
        return self.max_points * _BYTES_PER_POINT + _BODY_MARGIN_BYTES
