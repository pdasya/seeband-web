import time
from concurrent.futures import Future
from pathlib import Path

import pytest
import seeband_core
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError
from seeband_api.app.main import create_app
from seeband_api.app.settings import Settings
from seeband_api.shared import version as version_module
from seeband_api.shared.errors import ApiError, ErrorDetail
from seeband_api.shared.version import API_COMMIT, API_VERSION


class Body(BaseModel):
    seebeck_v_per_k: list[float]


def _app_with_test_routes() -> FastAPI:
    app = create_app()
    router = APIRouter(prefix="/api/test")

    @router.post("/validated")
    async def validated(body: Body) -> int:
        return len(body.seebeck_v_per_k)

    @router.get("/api-error")
    async def api_error() -> None:
        raise ApiError(
            409,
            "bad_state",
            "State is bad",
            details=[ErrorDetail(location=["body", 1], code="bad_item", message="Item is bad")],
        )

    @router.get("/dict-detail")
    async def dict_detail() -> None:
        raise HTTPException(400, detail={"reason": "structured"})

    @router.get("/crash")
    async def crash() -> None:
        raise RuntimeError("private text")

    app.include_router(router)
    return app


@pytest.fixture
def client() -> TestClient:
    return TestClient(_app_with_test_routes())


def test_health_returns_status_and_version(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": API_VERSION,
        "commit": API_COMMIT,
        "core_version": seeband_core.__version__,
    }


def test_ready_answers_once_the_calculation_workers_have_started() -> None:
    with TestClient(create_app()) as client:
        deadline = time.monotonic() + 60
        response = client.get("/api/ready")
        while response.status_code == 503 and time.monotonic() < deadline:
            time.sleep(0.1)
            response = client.get("/api/ready")

        assert response.status_code == 200
        assert response.json() == {"status": "ready"}


def test_ready_refuses_while_the_workers_are_not_ready() -> None:
    with TestClient(create_app()) as client:
        pool = client.app.state.calc_pool  # type: ignore[attr-defined]
        pool._warming = [Future()]  # A warm-up that has not answered.

        response = client.get("/api/ready")

        assert response.status_code == 503
        assert response.json()["code"] == "not_ready"
        assert response.headers["Retry-After"] == "1"
        # Health still says the server answers.
        assert client.get("/api/health").status_code == 200
        pool._warming = []


def test_the_commit_comes_from_the_environment_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEEBAND_COMMIT", "abc123")
    assert version_module._commit() == "abc123"
    # A full hash reads as git's short form, as a commit found in git does.
    monkeypatch.setenv("SEEBAND_COMMIT", "0123456789abcdef0123456789abcdef01234567")
    assert version_module._commit() == "0123456789ab"


def test_a_package_outside_its_own_checkout_names_no_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Inside another repository git would answer with that one's commit, which is wrong."""
    monkeypatch.delenv("SEEBAND_COMMIT", raising=False)
    monkeypatch.setattr(version_module, "_CHECKOUT", tmp_path)
    assert version_module._commit() is None
    (tmp_path / ".git").mkdir()
    assert version_module._commit() is None


def test_in_a_checkout_the_commit_is_its_head(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests run in the repository, so git knows the commit, and -dirty marks local changes."""
    monkeypatch.delenv("SEEBAND_COMMIT", raising=False)
    commit = version_module._commit()
    assert commit is not None
    assert len(commit.removesuffix("-dirty")) == 12


def test_with_no_git_and_no_setting_the_commit_is_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SEEBAND_COMMIT", raising=False)
    monkeypatch.setenv("PATH", "")
    assert version_module._commit() is None


def test_unknown_path_uses_the_error_format(client: TestClient) -> None:
    response = client.get("/api/nothing-here")

    assert response.status_code == 404
    assert response.json() == {"code": "not_found", "message": "Not Found", "details": []}


def test_wrong_method_uses_the_error_format_and_keeps_allow(client: TestClient) -> None:
    response = client.post("/api/health")

    assert response.status_code == 405
    assert response.json()["code"] == "method_not_allowed"
    assert response.headers["allow"] == "GET"


def test_validation_error_names_the_problem(client: TestClient) -> None:
    response = client.post("/api/test/validated", json={"seebeck_v_per_k": [1.0, "bad"]})

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["message"] == "Invalid request"
    assert len(body["details"]) == 1
    assert body["details"][0]["location"] == ["body", "seebeck_v_per_k", 1]
    assert body["details"][0]["code"] == "float_parsing"
    assert set(body["details"][0]) == {"location", "code", "message"}


def test_validation_error_leaves_out_pydantic_copy_of_the_input(client: TestClient) -> None:
    # A string in place of a list ends in an error that Pydantic reports with the input.
    response = client.post("/api/test/validated", json={"seebeck_v_per_k": "PRIVATE-VALUE"})

    assert response.status_code == 422
    assert "PRIVATE-VALUE" not in response.text


@pytest.mark.parametrize(
    "content",
    [b"{not json PRIVATE-VALUE", b'{"seebeck_v_per_k": [1.0, NaN, "PRIVATE-VALUE"]}'],
)
def test_malformed_body_uses_the_error_format(client: TestClient, content: bytes) -> None:
    response = client.post(
        "/api/test/validated", content=content, headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert "PRIVATE-VALUE" not in response.text


def test_http_exception_with_a_detail_that_is_not_text_uses_the_error_format(
    client: TestClient,
) -> None:
    response = client.get("/api/test/dict-detail")

    assert response.status_code == 400
    assert response.json() == {"code": "http_error", "message": "HTTP error", "details": []}


def test_api_error_uses_the_error_format(client: TestClient) -> None:
    response = client.get("/api/test/api-error")

    assert response.status_code == 409
    assert response.json() == {
        "code": "bad_state",
        "message": "State is bad",
        "details": [{"location": ["body", 1], "code": "bad_item", "message": "Item is bad"}],
    }


def test_unhandled_exception_uses_the_error_format_without_its_message(
    client: TestClient,
) -> None:
    # TestClient raises any exception that leaves the app, so this also shows that none does.
    response = client.get("/api/test/crash")

    assert response.status_code == 500
    assert response.json() == {
        "code": "internal_error",
        "message": "Internal server error",
        "details": [],
    }


def test_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEEBAND_API_PORT", "9123")
    monkeypatch.setenv("SEEBAND_API_LOG_LEVEL", "WARNING")

    settings = Settings()

    assert settings.port == 9123
    assert settings.log_level == "WARNING"


def test_invalid_log_level_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEEBAND_API_LOG_LEVEL", "LOUD")

    with pytest.raises(ValidationError):
        Settings()
