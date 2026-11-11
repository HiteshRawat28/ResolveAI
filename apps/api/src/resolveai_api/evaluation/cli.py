import argparse
import asyncio
import json
from pathlib import Path

from resolveai_api.config import ApiSettings
from resolveai_api.llm.factory import build_model_provider

from .judge import ModelExplanationJudge
from .reporting import compare_reports, read_report, write_csv, write_json
from .runner import EvaluationRunner

SMOKE_SCENARIOS = [
    "payment_captured_order_missing",
    "duplicate_webhook_easy",
    "agent_crash_after_mutation_hard",
]


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Run reproducible ResolveAI evaluations")
    commands = root.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="execute a scenario dataset")
    run.add_argument("--scenario", action="append", dest="scenarios")
    run.add_argument("--difficulty", action="append", choices=("easy", "medium", "hard"))
    run.add_argument("--runs", type=int, default=1)
    run.add_argument("--seed", type=int, default=20261111)
    run.add_argument("--smoke", action="store_true")
    run.add_argument("--judge", choices=("none", "openai"), default="none")
    run.add_argument("--json", type=Path, default=Path("artifacts/evaluation/report.json"))
    run.add_argument("--csv", type=Path, default=Path("artifacts/evaluation/report.csv"))
    run.add_argument("--compare", type=Path)
    run.add_argument("--regression-threshold", type=float, default=0.0)
    compare = commands.add_parser("compare", help="compare two JSON reports")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    compare.add_argument("--threshold", type=float, default=0.0)
    compare.add_argument("--output", type=Path)
    return root


async def run_command(args: argparse.Namespace) -> int:
    judge = None
    if args.judge == "openai":
        settings = ApiSettings()
        if settings.llm_provider != "openai":
            raise ValueError("LLM_PROVIDER=openai is required when --judge=openai")
        judge = ModelExplanationJudge(build_model_provider(settings))
    scenarios = SMOKE_SCENARIOS if args.smoke and not args.scenarios else args.scenarios
    report = await EvaluationRunner(judge=judge).run(
        scenario_ids=scenarios,
        difficulties=set(args.difficulty or []),
        runs_per_scenario=args.runs,
        base_seed=args.seed,
    )
    write_json(report, args.json)
    write_csv(report, args.csv)
    print(json.dumps([item.model_dump(mode="json") for item in report.aggregates], indent=2))
    if args.compare:
        comparison = compare_reports(
            read_report(args.compare), report, threshold=args.regression_threshold
        )
        print(comparison.model_dump_json(indent=2))
        return 0 if comparison.compatible and not comparison.regressions else 1
    return 0


def compare_command(args: argparse.Namespace) -> int:
    report = compare_reports(
        read_report(args.baseline), read_report(args.candidate), threshold=args.threshold
    )
    payload = report.model_dump_json(indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload)
    return 0 if report.compatible and not report.regressions else 1


def main() -> int:
    args = parser().parse_args()
    if args.command == "run":
        return asyncio.run(run_command(args))
    return compare_command(args)


if __name__ == "__main__":
    raise SystemExit(main())
