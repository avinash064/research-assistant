import httpx
import pytest

from ris.qualify import provider_probe as pp

ALL_KEYS = ["GEMINI_API_KEY", "GOOGLE_API_KEY", "NVIDIA_API_KEY", "NGC_API_KEY", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ALL_KEYS:
        monkeypatch.delenv(k, raising=False)


def fake_get(status, payload):
    def _get(url, headers=None, timeout=None):
        return httpx.Response(status, json=payload, request=httpx.Request("GET", url))
    return _get


def test_absent_credentials_send_nothing(monkeypatch):
    monkeypatch.setattr(pp.httpx, "get", lambda *a, **k: pytest.fail("must not send a request"))
    for name in ("google", "nvidia", "huggingface"):
        with pytest.raises(SystemExit) as exc:
            pp.main([name])
        assert exc.value.code == 3


def test_nvidia_listing_alone_is_inconclusive(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-" + "x" * 30)
    monkeypatch.setattr(pp.httpx, "get", fake_get(200, {"data": [{"id": "nvidia/nemotron-3.5-lightning-30b-a3b"}]}))
    monkeypatch.setattr(pp.httpx, "post", lambda *a, **k: pytest.fail("no spend without --allow-min-spend"))
    with pytest.raises(SystemExit) as exc:
        pp.main(["nvidia"])
    assert exc.value.code == 4


def test_nvidia_min_spend_validation(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-" + "x" * 30)
    monkeypatch.setattr(pp.httpx, "get", fake_get(200, {"data": [{"id": "meta/llama"},
                                                                  {"id": "nvidia/nemotron-3.5-lightning-30b-a3b"}]}))
    sent = {}

    def post(url, headers=None, json=None, timeout=None):
        sent.update(json)
        return httpx.Response(200, json={"choices": []}, request=httpx.Request("POST", url))

    monkeypatch.setattr(pp.httpx, "post", post)
    pp.main(["nvidia", "--allow-min-spend"])
    assert sent["max_tokens"] == 1 and "lightning" in sent["model"]


def test_huggingface_whoami_reports_role_not_username(monkeypatch, capsys):
    monkeypatch.setenv("HF_TOKEN", "hf_" + "y" * 34)
    monkeypatch.setattr(pp.httpx, "get", fake_get(200, {"type": "user", "name": "secret-username",
                                                        "auth": {"accessToken": {"role": "read"}}}))
    pp.main(["huggingface"])
    out = capsys.readouterr().out
    assert "token role=read" in out and "secret-username" not in out


def test_rejected_key_fails(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "z" * 35)
    monkeypatch.setattr(pp.httpx, "get", fake_get(400, {"error": {"message": "API key not valid"}}))
    with pytest.raises(SystemExit) as exc:
        pp.main(["google"])
    assert exc.value.code == 1
