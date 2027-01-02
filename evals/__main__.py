"""Command line of the evaluation.

    python -m evals check-topics                 # do the sources still say it?
    python -m evals generate --run NAME          # write the reports (model + search quota)
    python -m evals score --run NAME             # score them with a second model
    python -m evals report --run NAME            # print the tables

``generate`` and ``score`` skip what is already there. When a free quota runs out they
stop with exit code 3; start the same command again once the quota is back.
"""

from __future__ import annotations

import argparse
import sys
from functools import partial
from pathlib import Path

from research_team.claims import MAX_ANSWER_TOKENS
from research_team.config import AppConfig
from research_team.llm import METER, complete, meter_key
from research_team.pages import PageReader
from research_team.providers import provider_spec
from research_team.scholar import PubMedReader
from research_team.workflow import DEPTHS, ResearchOptions, run_research_workflow

from . import runner, summary
from .topics import TOPIC_SETS, Topic, find_missing_anchors, load_topics

RESULTS = Path(__file__).with_name("results")
DEFAULT_MODEL = "openai/gpt-oss-120b"
#: Another model family than the writer's, with a daily quota of its own on Groq.
DEFAULT_JUDGE = "qwen/qwen3.8-27b"
EXIT_INCOMPLETE = 3
SET_HELP = "the test topics, or the development topics used for tuning (default: test)"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__)
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check-topics", help="look every point up on its source page")
    check.add_argument("--set", choices=TOPIC_SETS, default="test", help=SET_HELP)
    for name, text in (
        ("generate", "write the missing reports"),
        ("score", "score the reports that have no scores yet"),
        ("report", "print the comparison"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--run", required=True, help="folder name under evals/results/")
        if name == "report":
            command.add_argument("--against", help="a second folder to compare with")
        else:
            command.add_argument("--set", choices=TOPIC_SETS, default="test", help=SET_HELP)
        if name == "generate":
            command.add_argument("--model", default=DEFAULT_MODEL)
            command.add_argument("--depth", choices=DEPTHS, default="standard")
            command.add_argument("--topics", default="", help="comma-separated ids (default: all)")
            command.add_argument(
                "--reserve",
                type=int,
                default=30,
                help="stop when this few of the day's model requests are left (default: 30)",
            )
        if name == "score":
            command.add_argument("--judge", default=DEFAULT_JUDGE)
    return parser


def _config() -> AppConfig:
    # No fallback: a report half written by another model would compare nothing. A longer
    # wait than the app's, so that a full minute's token window can pass twice.
    config = AppConfig.from_env()
    return config.with_overrides(fallback_providers=(), rate_limit_max_wait=180)


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _finish(outcome: runner.Outcome, noun: str) -> int:
    _log(f"{outcome.done} {noun} finished in this run")
    if outcome.stopped:
        _log(f"Stopped: {outcome.stopped}")
        return EXIT_INCOMPLETE
    return 0


def _select(topics: list[Topic], ids: str) -> list[Topic]:
    wanted = [part.strip() for part in ids.split(",") if part.strip()]
    unknown = set(wanted) - {topic.id for topic in topics}
    if unknown:
        raise SystemExit(f"Unknown topics: {', '.join(sorted(unknown))}")
    return [topic for topic in topics if not wanted or topic.id in wanted]


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parser().parse_args(argv)
    if args.command == "report":
        runs = [args.run, *([args.against] if args.against else [])]
        print(summary.render(*(RESULTS / run for run in runs)), end="")
        return 0
    topics = load_topics(TOPIC_SETS[args.set])

    if args.command == "check-topics":
        problems = find_missing_anchors(topics, PubMedReader(PageReader()).read)
        for problem in problems:
            print(problem)
        points = sum(len(topic.points) for topic in topics)
        print(f"{points - len(problems)} of {points} points were found on their source page")
        return 1 if problems else 0

    folder = RESULTS / args.run
    config = _config()
    if args.command == "generate":
        options = ResearchOptions(depth=args.depth, model=args.model)
        systems: dict[str, runner.System] = {
            summary.CURRENT: lambda topic, observe, journal: run_research_workflow(
                topic, config, options, on_progress=observe, journal=journal
            ),
        }
        # One tiny request, so that the reserve also holds for the first report.
        writer = provider_spec(config.llm_provider, config, args.model)
        complete(writer, config, "Reply with OK.", "OK?", max_tokens=20)
        outcome = runner.generate(
            _select(topics, args.topics),
            systems,
            folder,
            requests_left=lambda: METER.requests_left(meter_key(writer)),
            reserve=args.reserve,
            log=_log,
        )
        return _finish(outcome, "reports")

    spec = provider_spec(config.llm_provider, config, args.judge)
    ask = partial(complete, spec, config, max_tokens=MAX_ANSWER_TOKENS, json_mode=True)
    outcome = runner.score(
        topics,
        folder,
        ask=ask,
        fetch=PubMedReader(PageReader(), api_key=config.ncbi_api_key).read,
        judge=args.judge,
        log=_log,
    )
    return _finish(outcome, "scores")


if __name__ == "__main__":
    raise SystemExit(main())
