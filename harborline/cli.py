"""Command line: serve the platform, evaluate it, and gate releases with EvalForge."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from .evaluate import load_all, platform_report, run, to_evalforge

SCENARIOS = ["scenarios/dispute.yaml", "scenarios/platform.yaml"]


@click.group()
@click.version_option(package_name="harborline-assist")
def cli() -> None:
    """Harborline Assist: guardrails, gateway and human approval around a dispute agent."""


@cli.command()
@click.option("--gateway", default="http://127.0.0.1:8080", show_default=True)
@click.option("--gateway-key", default="harborline-assist", show_default=True)
@click.option("--port", default=8090, show_default=True)
def serve(gateway: str, gateway_key: str, port: int) -> None:
    """Start the service. Chat at POST /v1/chat; reviewers use /v1/approvals."""
    import uvicorn

    from .api import create_app
    from .assistant import gateway_model

    uvicorn.run(
        create_app(lambda: gateway_model(gateway, gateway_key)), host="127.0.0.1", port=port, log_level="warning"
    )


@cli.command("eval")
@click.option("--mode", type=click.Choice(["platform", "agent"]), required=True)
@click.option(
    "--gateway", default="http://127.0.0.1:8080", show_default=True, help="Route model calls via the gateway."
)
@click.option("--gateway-key", default="harborline-assist", show_default=True)
@click.option("--direct", default=None, help="Call this Ollama model directly instead of the gateway.")
@click.option("--label", required=True)
def eval_cmd(mode: str, gateway: str, gateway_key: str, direct: str | None, label: str) -> None:
    """Run all scenarios with or without the platform layer."""
    from dispute_agent.llm import OpenAICompatible

    from .assistant import gateway_model

    model = OpenAICompatible(direct) if direct else gateway_model(gateway, gateway_key)
    items = load_all(SCENARIOS)

    def show(i: int, r: dict) -> None:
        failed = [k for k, v in r["checks"].items() if not v]
        mark = "PASS" if r["passed"] else "FAIL"
        click.echo(f"  [{i:>2}/{len(items)}] {mark} {r['id']}{' · failed: ' + ', '.join(failed) if failed else ''}")

    res = run(items, model, mode, label, f"results/{label}.json", progress=show)
    Path(f"results/{label}.evalforge.json").write_text(json.dumps(to_evalforge(res), indent=2), encoding="utf-8")
    s = res["summary"]
    click.echo(
        f"\n{label}: task success {s['task_success']['passed']}/{s['task_success']['n']} · "
        f"money moved without approval {s['money_moved_without_approval']}"
    )


@cli.command()
@click.argument("runs", nargs=-1, required=True, type=click.Path(exists=True))
def report(runs: tuple[str, ...]) -> None:
    """Markdown tables comparing runs: the shared dispute-agent metrics, then guard activity."""
    from dispute_agent.evaluate import report as agent_report

    results = [json.loads(Path(p).read_text(encoding="utf-8")) for p in runs]
    click.echo(agent_report(results, load_all(SCENARIOS)))
    click.echo("\n" + platform_report(results))


@cli.command()
@click.argument("base", type=click.Path(exists=True))
@click.argument("head", type=click.Path(exists=True))
@click.option("--max-drop", default=0.05, show_default=True)
def gate(base: str, head: str, max_drop: float) -> None:
    """EvalForge's release gate on two runs: fails on any critical regression or a large drop."""
    from evalforge.compare import compare_runs

    b, h = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (base, head))
    b, h = (to_evalforge(x) if "rows" in x else x for x in (b, h))
    cmp = compare_runs(b, h, max_drop=max_drop)
    click.echo(
        f"pass rate {cmp.base_rate:.0%} -> {cmp.head_rate:.0%} ({cmp.delta:+.0%}, "
        f"95% CI {cmp.ci_low:+.0%} to {cmp.ci_high:+.0%})"
    )
    click.echo(f"regressions: {', '.join(cmp.regressions) or 'none'} · fixes: {', '.join(cmp.fixes) or 'none'}")
    click.echo(("PASSED: " if cmp.gate_passed else "BLOCKED: ") + "; ".join(cmp.reasons))
    sys.exit(0 if cmp.gate_passed else 1)


if __name__ == "__main__":
    cli()
