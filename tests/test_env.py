import os

from ris.common.env import load_env, parse_env
from ris.common.redact import redact


def test_parse_formats_and_reports_bad_lines():
    values, bad = parse_env(
        "# comment\nHF_TOKEN=hf_abc\nexport NVIDIA_API_KEY='nvapi-x'\nGEMINI_API_KEY=\"AIza y\"\n"
        "PLAIN=value # trailing\nhf_baretokenwithoutname\n\nEMPTY=\n"
    )
    assert values == {"HF_TOKEN": "hf_abc", "NVIDIA_API_KEY": "nvapi-x", "GEMINI_API_KEY": "AIza y",
                      "PLAIN": "value", "EMPTY": ""}
    assert bad == [6]


def test_load_does_not_override_and_values_are_redacted(tmp_path, monkeypatch, capsys):
    secret = "hf_" + "Q" * 34
    env = tmp_path / ".env"
    env.write_text(f"RIS_TEST_TOKEN={secret}\nRIS_TEST_EXISTING=from-file\n")
    env.chmod(0o600)
    monkeypatch.setenv("RIS_TEST_EXISTING", "from-process")
    monkeypatch.delenv("RIS_TEST_TOKEN", raising=False)
    newly = load_env(env)
    try:
        assert newly == ["RIS_TEST_TOKEN"]
        assert os.environ["RIS_TEST_EXISTING"] == "from-process"
        assert secret not in redact(f"log line with {secret} inside")
        assert secret not in capsys.readouterr().err
    finally:
        os.environ.pop("RIS_TEST_TOKEN", None)


def test_world_readable_env_warns(tmp_path, capsys):
    env = tmp_path / ".env"
    env.write_text("RIS_TEST_X=1\n")
    env.chmod(0o644)
    try:
        load_env(env)
        assert "chmod 600" in capsys.readouterr().err
    finally:
        os.environ.pop("RIS_TEST_X", None)


def test_comment_only_value_is_empty():
    values, _ = parse_env("GEMINI_API_KEY=   # unblocks P0.07\nNVIDIA_API_KEY=#x\n")
    assert values == {"GEMINI_API_KEY": "", "NVIDIA_API_KEY": ""}
