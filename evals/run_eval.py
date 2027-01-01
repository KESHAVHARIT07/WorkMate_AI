"""Measure how often the WorkMate agent calls the right MCP tools.

Each prompt in prompts.jsonl lists the tools that must be called ("expect")
and tools that must not be called ("forbid", "*" means no tool at all).
Every prompt runs against a fresh copy of the demo database, so actions in
one prompt don't affect the next.

Usage (needs GEMINI_API_KEY in the environment or .streamlit/secrets.toml):
    python evals/run_eval.py                # all prompts
    python evals/run_eval.py --limit 5      # quick check
Results are written to evals/results.md and evals/results.json.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import tomllib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from workmate import db  # noqa: E402
from workmate.agent import GeminiLLM, run_agent  # noqa: E402

HERE = Path(__file__).resolve().parent


def load_key() -> str:
    key = os.getenv("GEMINI_API_KEY")
    secrets = ROOT / ".streamlit" / "secrets.toml"
    if not key and secrets.exists():
        conf = tomllib.loads(secrets.read_text(encoding="utf-8"))
        key = conf.get("GEMINI_API_KEY")
        os.environ.setdefault("GEMINI_MODEL", conf.get("GEMINI_MODEL", ""))
    if not key:
        sys.exit("Set GEMINI_API_KEY or create .streamlit/secrets.toml first.")
    return key


def judge(case: dict, called: list[str]) -> tuple[bool, str]:
    missing = [t for t in case.get("expect", []) if t not in called]
    forbid = case.get("forbid", [])
    bad = called if "*" in forbid else [t for t in called if t in forbid]
    if missing:
        return False, f"missing {', '.join(missing)}"
    if bad:
        return False, f"should not call {', '.join(sorted(set(bad)))}"
    return True, ""


async def run_case(llm: GeminiLLM, case: dict) -> dict:
    path = db.new_guest_db()
    start = time.perf_counter()
    try:
        reply = await run_agent(llm, case["prompt"], [], db.DEMO_EMP_ID, path)
        called = [f"{s.server.split()[0].lower()}_{s.tool}" for s in reply.steps]
        text, error = reply.text, None
    except Exception as e:  # count API failures as failures, but keep going
        called, text, error = [], "", str(e)
    finally:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass  # old guest files are cleaned up automatically later
    ok, why = judge(case, called) if error is None else (False, f"error: {error[:120]}")
    return {**case, "called": called, "passed": ok, "reason": why, "answer": text,
            "seconds": round(time.perf_counter() - start, 2)}


def write_report(results: list[dict], model: str) -> None:
    passed = sum(r["passed"] for r in results)
    by_cat = defaultdict(lambda: [0, 0])
    for r in results:
        by_cat[r["category"]][0] += r["passed"]
        by_cat[r["category"]][1] += 1
    avg = sum(r["seconds"] for r in results) / len(results)
    steps = sum(len(r["called"]) for r in results) / len(results)

    lines = [
        "# WorkMate agent evaluation",
        "",
        f"Model: `{model}` · Prompts: {len(results)} · Date: {time.strftime('%Y-%m-%d')}",
        "",
        f"**Tool-call accuracy: {passed}/{len(results)} = {100 * passed / len(results):.1f}%**",
        f"Average response time: {avg:.1f} s · Average tool calls per prompt: {steps:.1f}",
        "",
        "| Category | Passed | Accuracy |",
        "|---|---|---|",
    ]
    for cat, (p, n) in by_cat.items():
        lines.append(f"| {cat} | {p}/{n} | {100 * p / n:.0f}% |")
    lines += ["", "## Every prompt", "", "| # | Prompt | Tools called | Result |", "|---|---|---|---|"]
    for r in results:
        mark = "✅" if r["passed"] else f"❌ {r['reason']}"
        lines.append(f"| {r['id']} | {r['prompt']} | {', '.join(r['called']) or '(none)'} | {mark} |")
    (HERE / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    update_readme(passed, len(results), model, by_cat)
    (HERE / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")


def update_readme(passed: int, total: int, model: str, by_cat: dict) -> None:
    """Write the latest score into the README between the eval markers."""
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    start, end = "<!-- eval-start -->", "<!-- eval-end -->"
    if start not in text or end not in text:
        return
    cats = ", ".join(f"{c} {100 * p / n:.0f}%" for c, (p, n) in by_cat.items())
    block = (f"{start}\n**Tool-call accuracy: {100 * passed / total:.1f}% ({passed}/{total} prompts)** with "
             f"`{model}` on {time.strftime('%Y-%m-%d')}. By category: {cats}. "
             f"Full table: [evals/results.md](evals/results.md).\n{end}")
    before, rest = text.split(start, 1)
    after = rest.split(end, 1)[1]
    readme.write_text(before + block + after, encoding="utf-8")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only run the first N prompts")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between prompts (free-tier rate limits)")
    args = ap.parse_args()

    llm = GeminiLLM(load_key())
    cases = [json.loads(line) for line in (HERE / "prompts.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.limit:
        cases = cases[: args.limit]

    results = []
    for i, case in enumerate(cases, 1):
        r = await run_case(llm, case)
        if r["reason"].startswith("error") and ("429" in r["reason"] or "RESOURCE_EXHAUSTED" in r["reason"]):
            print("   rate limited, waiting 45 s and retrying once...")
            await asyncio.sleep(45)
            r = await run_case(llm, case)
        results.append(r)
        status = "PASS" if r["passed"] else f"FAIL ({r['reason']})"
        print(f"[{i:2}/{len(cases)}] {status:40.40} {case['prompt'][:60]}")
        if i < len(cases):
            await asyncio.sleep(args.delay)

    write_report(results, llm.model)
    passed = sum(r["passed"] for r in results)
    print(f"\nTool-call accuracy: {passed}/{len(results)} = {100 * passed / len(results):.1f}%")
    print("Report written to evals/results.md")


if __name__ == "__main__":
    asyncio.run(main())
