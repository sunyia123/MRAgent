import pytest
import requests

from llm.siliconflow_key_router import (
    NoAvailableSiliconFlowKey,
    SiliconFlowKeyPoolFileError,
    SiliconFlowKeyProbeError,
    SiliconFlowKeyRouter,
    check_siliconflow_key,
    is_balance_exhaustion_error,
)


class _Response:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def test_router_skips_unusable_keys_and_keeps_selected_position():
    states = {"key-1": False, "key-2": True, "key-3": True}
    checked = []
    router = SiliconFlowKeyRouter(
        states,
        probe=lambda key: checked.append(key) is None and states[key],
    )

    assert router.select_key() == "key-2"
    assert router.current_index == 1
    assert checked == ["key-1", "key-2"]

    checked.clear()
    assert router.select_key() == "key-2"
    assert checked == ["key-2"]


def test_rotate_key_skips_current_key():
    router = SiliconFlowKeyRouter(
        ["key-1", "key-2"], probe=lambda key: True
    )

    assert router.select_key() == "key-1"
    assert router.rotate_key() == "key-2"


def test_rotate_key_does_not_fall_back_to_failed_current_key():
    router = SiliconFlowKeyRouter(
        ["key-1", "key-2"], probe=lambda key: key == "key-1"
    )

    assert router.select_key() == "key-1"
    with pytest.raises(NoAvailableSiliconFlowKey, match="1 checked"):
        router.rotate_key()


def test_depleted_keys_are_not_revisited():
    checked = []
    router = SiliconFlowKeyRouter(
        ["key-1", "key-2", "key-3"],
        probe=lambda key: checked.append(key) is None,
    )

    assert router.select_key() == "key-1"
    assert router.rotate_key() == "key-2"
    assert router.rotate_key() == "key-3"
    with pytest.raises(NoAvailableSiliconFlowKey, match="0 checked"):
        router.rotate_key()
    assert checked == ["key-1", "key-2", "key-3"]


def test_router_reports_exhaustion_without_exposing_keys():
    router = SiliconFlowKeyRouter(
        ["first-secret", "second-secret"], probe=lambda key: False
    )

    with pytest.raises(NoAvailableSiliconFlowKey) as captured:
        router.select_key()

    message = str(captured.value)
    assert "2 checked" in message
    assert "first-secret" not in message
    assert "second-secret" not in message


def test_router_reads_pool_from_environment(monkeypatch):
    monkeypatch.setenv("TEST_SILICONFLOW_POOL", " key-1;key-2\nkey-1 ")
    router = SiliconFlowKeyRouter.from_env(
        "TEST_SILICONFLOW_POOL", probe=lambda key: key == "key-2"
    )

    assert router.select_key() == "key-2"


def test_router_reads_pool_from_local_file(tmp_path):
    pool_file = tmp_path / "siliconflow_api_keys.txt"
    pool_file.write_text(
        "# primary\n\n key-1 \nkey-2\nkey-1\n", encoding="utf-8"
    )
    router = SiliconFlowKeyRouter.from_file(
        pool_file, probe=lambda key: key == "key-2"
    )

    assert router.select_key() == "key-2"


def test_router_reports_an_unreadable_pool_file(tmp_path):
    missing_file = tmp_path / "missing.txt"

    with pytest.raises(SiliconFlowKeyPoolFileError, match="missing.txt"):
        SiliconFlowKeyRouter.from_file(missing_file)


def test_router_rejects_an_empty_pool():
    with pytest.raises(ValueError, match="pool is empty"):
        SiliconFlowKeyRouter([])


@pytest.mark.parametrize("status_code", [401, 403])
def test_probe_marks_key_level_http_failures_unusable(monkeypatch, status_code):
    monkeypatch.setattr(
        "llm.siliconflow_key_router.requests.get",
        lambda *args, **kwargs: _Response(status_code),
    )

    assert check_siliconflow_key("secret") is False


def test_probe_uses_models_endpoint_for_authentication(monkeypatch):
    captured = {}

    def request_get(url, **kwargs):
        captured.update(url=url, **kwargs)
        return _Response(200, {"data": []})

    monkeypatch.setattr(
        "llm.siliconflow_key_router.requests.get",
        request_get,
    )

    assert check_siliconflow_key("secret") is True
    assert captured["url"] == "https://api.siliconflow.cn/v1/models"
    assert captured["headers"]["Authorization"] == "Bearer secret"


@pytest.mark.parametrize("status_code", [429, 503])
def test_probe_does_not_rotate_on_provider_outage(monkeypatch, status_code):
    monkeypatch.setattr(
        "llm.siliconflow_key_router.requests.get",
        lambda *args, **kwargs: _Response(status_code),
    )

    with pytest.raises(SiliconFlowKeyProbeError, match=f"HTTP {status_code}"):
        check_siliconflow_key("secret")


def test_probe_wraps_network_errors(monkeypatch):
    def fail(*args, **kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr("llm.siliconflow_key_router.requests.get", fail)

    with pytest.raises(SiliconFlowKeyProbeError, match="reach the provider"):
        check_siliconflow_key("secret")


@pytest.mark.parametrize("status_code", [400, 401, 402, 403, 429, 500])
def test_only_explicit_balance_exhaustion_triggers_rotation(status_code):
    error = RuntimeError("provider error")
    error.status_code = status_code

    assert is_balance_exhaustion_error(error) is (status_code == 402)


def test_balance_exhaustion_is_found_through_wrapped_provider_error():
    class Response:
        status_code = 403

        @staticmethod
        def json():
            return {"code": 30001, "message": "balance insufficient"}

    provider_error = RuntimeError("provider error")
    provider_error.response = Response()
    wrapped = RuntimeError("embedding request failed")
    wrapped.__cause__ = provider_error

    assert is_balance_exhaustion_error(wrapped) is True
