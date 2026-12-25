"""Tests for the command-line interface (argument parsing, exit codes, streams)."""

from __future__ import annotations

import pytest

from research_team import cli
from research_team.crew import ResearchResult
from research_team.exceptions import RateLimitExceededError, WorkflowError
from research_team.logging_config import configure_logging, get_logger


def _fake_result(report="# Report") -> ResearchResult:
    return ResearchResult(
        topic="x",
        report=report,
        model="openai/gpt-oss-120b",
        duration_seconds=0.5,
        token_usage={"total_tokens": 42},
        document=report + "\n\n## Research Methodology",
    )


@pytest.fixture
def valid_env(monkeypatch, clean_env):
    monkeypatch.setenv("GROQ_API_KEY", "gk")
    monkeypatch.setenv("SERPER_API_KEY", "sk")


def _patch_workflow(monkeypatch, fn):
    monkeypatch.setattr("research_team.crew.run_research_workflow", fn)


def test_version_exits_zero():
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0


def test_help_exits_zero():
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0


def test_missing_topic_errors():
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2  # argparse usage error


def test_happy_path_prints_only_report_to_stdout(monkeypatch, valid_env, capsys):
    _patch_workflow(monkeypatch, lambda topic, config, options, on_progress: _fake_result())
    assert cli.main(["--topic", "multi-agent systems", "--quiet"]) == cli.EXIT_OK
    captured = capsys.readouterr()
    assert captured.out.strip() == "# Report"


def test_quiet_prints_the_report_as_it_is(monkeypatch, valid_env, capsys):
    report = "Ports `:100:` and :smile:\n\n```make\nall:\n\techo [bold]\n```"
    _patch_workflow(monkeypatch, lambda *a, **k: _fake_result(report))

    assert cli.main(["--topic", "x", "--quiet"]) == cli.EXIT_OK

    assert capsys.readouterr().out == report + "\n"


def test_square_brackets_in_the_topic_or_an_error_are_plain_text(monkeypatch, valid_env, capsys):
    def boom(topic, config, options, on_progress):
        raise WorkflowError("no access to [/etc/hosts]")

    _patch_workflow(monkeypatch, boom)

    assert cli.main(["--topic", "What is [/etc/hosts]?"]) == cli.EXIT_WORKFLOW_ERROR

    captured = capsys.readouterr()
    assert "What is [/etc/hosts]?" in captured.err
    assert "no access to [/etc/hosts]" in captured.err


def test_square_brackets_in_a_log_message_are_plain_text(monkeypatch, capsys):
    """The engine logs the topic and every search query, whatever they contain."""
    logger = get_logger()
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "propagate", logger.propagate)
    configure_logging("INFO")

    logger.info("Searched: %s", "[/etc/hosts] and List[int]")

    assert "[/etc/hosts] and List[int]" in capsys.readouterr().err


def test_a_report_that_cannot_be_saved_is_still_printed(monkeypatch, valid_env, tmp_path, capsys):
    _patch_workflow(monkeypatch, lambda *a, **k: _fake_result("# Not lost"))
    (tmp_path / "file").write_text("", encoding="utf-8")

    rc = cli.main(["--topic", "x", "--quiet", "-o", str(tmp_path / "file" / "report.md")])

    assert rc == cli.EXIT_WORKFLOW_ERROR
    captured = capsys.readouterr()
    assert captured.out == "# Not lost\n"
    assert "could not be saved" in captured.err


def test_output_file_contains_full_document(monkeypatch, valid_env, tmp_path):
    _patch_workflow(
        monkeypatch, lambda topic, config, options, on_progress: _fake_result("# Saved Report")
    )
    out = tmp_path / "nested" / "report.md"

    rc = cli.main(["--topic", "x", "--output", str(out), "--quiet"])

    assert rc == cli.EXIT_OK
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Saved Report")
    assert "## Research Methodology" in text


def test_config_error_returns_config_exit_code(monkeypatch, clean_env, capsys):
    # clean_env removes keys and disables .env loading -> config is invalid.
    rc = cli.main(["--topic", "x"])
    assert rc == cli.EXIT_CONFIG_ERROR
    captured = capsys.readouterr()
    assert "GROQ_API_KEY" in captured.err  # errors go to stderr...
    assert "GROQ_API_KEY" not in captured.out  # ...never to stdout


def test_workflow_error_returns_workflow_exit_code(monkeypatch, valid_env, capsys):
    def boom(topic, config, options, on_progress):
        raise WorkflowError("kaboom")

    _patch_workflow(monkeypatch, boom)
    assert cli.main(["--topic", "x", "--quiet"]) == cli.EXIT_WORKFLOW_ERROR
    assert "kaboom" in capsys.readouterr().err


def test_rate_limit_returns_workflow_exit_code(monkeypatch, valid_env):
    def boom(topic, config, options, on_progress):
        raise RateLimitExceededError("slow down")

    _patch_workflow(monkeypatch, boom)
    assert cli.main(["--topic", "x", "--quiet"]) == cli.EXIT_WORKFLOW_ERROR


def test_cli_overrides_reach_config_and_options(monkeypatch, valid_env):
    captured = {}

    def capture(topic, config, options, on_progress):
        captured.update(config=config, options=options)
        return _fake_result()

    _patch_workflow(monkeypatch, capture)
    argv = ["--topic", "x", "--quiet", "--model", "openai/gpt-oss-20b", "--temperature", "0.9"]
    argv += ["--max-tokens", "1536", "--depth", "deep", "--style", "tutorial"]
    argv += ["--workflow-timeout", "120"]
    cli.main(argv)

    cfg, opts = captured["config"], captured["options"]
    assert cfg.temperature == 0.9
    assert cfg.max_tokens == 1536
    assert cfg.workflow_timeout == 120
    assert opts.model == "openai/gpt-oss-20b"
    assert opts.depth == "deep"
    assert opts.report_style == "tutorial"


@pytest.mark.parametrize(
    ("argv", "env", "expected"),
    [
        (["--log-level", "ERROR"], "DEBUG", "ERROR"),
        (["--verbose"], "ERROR", "DEBUG"),
        ([], "warning", "WARNING"),
        ([], None, "INFO"),
    ],
)
def test_log_level_precedence(argv, env, expected):
    args = cli.build_parser().parse_args(["--topic", "x", *argv])
    assert cli._resolve_log_level(args, env) == expected


def test_log_level_env_is_applied(monkeypatch, valid_env):
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    seen = {}
    monkeypatch.setattr(cli, "configure_logging", lambda level, quiet: seen.update(level=level))
    _patch_workflow(monkeypatch, lambda topic, config, options, on_progress: _fake_result())
    cli.main(["--topic", "x"])
    assert seen["level"] == "WARNING"


# --------------------------------------------------------------------------- #
# --check-claims
# --------------------------------------------------------------------------- #
CITED = "- The default is 40. [docs](https://docs.example.org/guide)"


@pytest.fixture
def cited_run(monkeypatch, valid_env):
    """A finished run whose one cited page says what the report says."""
    from research_team.pages import Page, PageReader

    _patch_workflow(
        monkeypatch,
        lambda *a, **k: ResearchResult(
            topic="t", report=CITED, model="m", duration_seconds=1.0, document=CITED
        ),
    )
    monkeypatch.setattr(
        PageReader, "read", lambda self, url: Page(url, text="So the default is 40 here.")
    )
    asked = []

    def complete(spec, config, system, user, **kwargs):
        asked.append(spec.model)
        return '{"verdicts": [{"id": 1, "verdict": "supported", "quote": "the default is 40"}]}'

    monkeypatch.setattr("research_team.providers.complete", complete)
    return asked


def test_claims_are_not_checked_unless_asked(cited_run, tmp_path):
    target = tmp_path / "r.md"

    assert cli.main(["--topic", "t", "-q", "-o", str(target)]) == cli.EXIT_OK

    assert cited_run == []
    assert "Claim Check" not in target.read_text(encoding="utf-8")


def test_check_claims_adds_the_result_to_the_saved_document(cited_run, tmp_path, capsys):
    target = tmp_path / "r.md"
    argv = ["--topic", "t", "--check-claims", "--check-model", "judge-m", "-o", str(target)]

    assert cli.main(argv) == cli.EXIT_OK

    assert cited_run == ["judge-m"]
    assert "1 of 1 cited claims" in target.read_text(encoding="utf-8")
    captured = capsys.readouterr()
    assert "Claim Check" not in captured.out
    assert "Claim Check" in captured.err


@pytest.mark.parametrize("error", [RateLimitExceededError, ValueError])
def test_a_failed_check_does_not_cost_the_report(cited_run, monkeypatch, capsys, error):
    def limited(*args, **kwargs):
        raise error("no quota left")

    monkeypatch.setattr("research_team.providers.complete", limited)

    assert cli.main(["--topic", "t", "--check-claims"]) == cli.EXIT_OK

    captured = capsys.readouterr()
    assert "The default is 40" in captured.out
    assert "no quota left" in captured.err


def test_a_check_that_is_interrupted_does_not_cost_the_report(
    cited_run, monkeypatch, tmp_path, capsys
):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("research_team.providers.complete", interrupted)
    target = tmp_path / "r.md"

    rc = cli.main(["--topic", "t", "-q", "--check-claims", "-o", str(target)])

    assert rc == cli.EXIT_INTERRUPTED
    assert "The default is 40" in capsys.readouterr().out
    assert "The default is 40" in target.read_text(encoding="utf-8")
