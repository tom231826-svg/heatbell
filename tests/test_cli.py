"""CLI behaviour, including the do-no-harm fallback and separate-AI-file rules."""

from heatbell import llm
from heatbell.brief import ADVISORY_NOTICE
from heatbell.cli import main

from .conftest import path

ARTIFACTS = ["brief.md", "counties.csv", "decision_log.json", "radio_script.md", "sms.txt"]


def _args(*extra):
    return [
        "--config", str(path("config/southsudan.yaml")),
        "--forecast", str(path("examples/forecast_sample.json")),
        *extra,
    ]


def test_check_validates_config_and_sample(capsys):
    assert main(["check", *_args()]) == 0
    out = capsys.readouterr().out
    assert "OK: South Sudan config valid" in out
    assert "12 counties" in out
    assert "top=Renk (extreme)" in out


def test_run_writes_the_full_advisory_pack(tmp_path, capsys):
    assert main(["run", *_args("--out", str(tmp_path))]) == 0
    for name in ARTIFACTS:
        assert (tmp_path / name).exists(), name
    out = capsys.readouterr().out
    assert "assessed 12 counties" in out
    assert "top=Renk" in out


def test_run_defaults_resolve_from_the_repo_root(tmp_path, monkeypatch, capsys):
    # README quickstart: `heatbell run --out DIR` with no other flags.
    monkeypatch.chdir(path(""))
    assert main(["run", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "brief.md").exists()


def test_run_llm_flag_without_key_falls_back_silently(tmp_path, capsys):
    # Do-no-harm rule 4: --llm with no key still succeeds, deterministically.
    assert main(["run", "--llm", *_args("--out", str(tmp_path))]) == 0
    for name in ARTIFACTS:
        assert (tmp_path / name).exists(), name
    assert not (tmp_path / "radio_script_ai.md").exists()
    assert "deterministic templates used" in capsys.readouterr().out


def test_run_llm_writes_separate_ai_file_and_keeps_deterministic_one(tmp_path, monkeypatch, capsys):
    # Do-no-harm rule 3: AI output goes to radio_script_ai.md; the
    # deterministic radio_script.md is byte-identical to a no-LLM run.
    plain_dir = tmp_path / "plain"
    ai_dir = tmp_path / "ai"
    assert main(["run", *_args("--out", str(plain_dir))]) == 0

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "generate", lambda system, user, max_tokens=1200: "POLISHED\n" + user)
    assert main(["run", "--llm", *_args("--out", str(ai_dir))]) == 0

    ai_script = (ai_dir / "radio_script_ai.md").read_text(encoding="utf-8")
    assert ai_script.startswith("POLISHED")
    assert ADVISORY_NOTICE in ai_script
    deterministic = (ai_dir / "radio_script.md").read_text(encoding="utf-8")
    assert deterministic == (plain_dir / "radio_script.md").read_text(encoding="utf-8")
    assert not deterministic.startswith("POLISHED")
    assert "+ AI-polished radio script" in capsys.readouterr().out


def test_missing_config_exits_2_with_error(tmp_path, capsys):
    code = main([
        "run", "--config", str(tmp_path / "nope.yaml"),
        "--forecast", str(path("examples/forecast_sample.json")),
        "--out", str(tmp_path),
    ])
    assert code == 2
    assert "error:" in capsys.readouterr().err


def test_missing_fixture_exits_2_with_error(tmp_path, capsys):
    code = main([
        "check", "--config", str(path("config/southsudan.yaml")),
        "--forecast", str(tmp_path / "nope.json"),
    ])
    assert code == 2
    assert "error:" in capsys.readouterr().err
