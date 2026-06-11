"""End-to-end latency benchmark across UC1 and UC2 through the real staged
pipelines (primary -> validate -> judge -> regenerate). Captures per-stage
timings and totals so we can see where time goes and compare configs.

Usage:
    python -m scripts.bench_latency            # all cases, both UCs
    python -m scripts.bench_latency --uc uc2   # only UC2
    python -m scripts.bench_latency --only 5   # 1-indexed case
"""

import argparse
import sys
import time

from dotenv import load_dotenv

load_dotenv()

from eval.cases import CANONICAL_CASES
from src.api import _detect_stages, _interpret_stages
from src.guardrails import judge as judge_mod
from src.llm import openai_client as oc


def drain(stages):
    timings = {}
    stage_starts = {}
    result = None
    for kind, payload in stages:
        if kind == "result":
            result = payload
        elif kind == "stage":
            st = payload["stage"]
            if payload["status"] == "done" and "ms" in payload:
                timings[st] = payload["ms"]
    return result, timings


def run_uc(uc, case, idx):
    t0 = time.monotonic()
    if uc == "uc1":
        gen = _interpret_stages(case.exam, True, f"bench-{idx}")
    else:
        gen = _detect_stages(case.exam, True, f"bench-{idx}")
    try:
        result, timings = drain(gen)
    except Exception as e:
        total = int((time.monotonic() - t0) * 1000)
        return {"error": f"{type(e).__name__}: {str(e)[:80]}", "total": total}
    total = int((time.monotonic() - t0) * 1000)
    timings["total"] = total
    return timings


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--uc", choices=["uc1", "uc2", "both"], default="both")
    p.add_argument("--only", type=int, default=None)
    p.add_argument("--timeout", type=float, default=120.0)
    args = p.parse_args()

    # No retries so timings are clean; generous timeout.
    from openai import OpenAI
    oc._client = OpenAI(timeout=args.timeout, max_retries=0)
    judge_mod._client = OpenAI(timeout=args.timeout, max_retries=0)

    cases = CANONICAL_CASES
    if args.only:
        cases = [CANONICAL_CASES[args.only - 1]]

    ucs = ["uc1", "uc2"] if args.uc == "both" else [args.uc]

    rows = []
    for uc in ucs:
        for i, case in enumerate(cases, 1):
            print(f"[{uc}] {case.name}...", file=sys.stderr)
            t = run_uc(uc, case, i)
            rows.append((uc, case.name, t))
            print(f"   {t}", file=sys.stderr)

    print("\n" + "=" * 100)
    hdr = f"{'uc':<5}{'case':<42}{'primary':>9}{'detect':>8}{'judge':>8}{'regen':>9}{'total':>9}"
    print(hdr)
    print("-" * 100)
    for uc, name, t in rows:
        if "error" in t:
            print(f"{uc:<5}{name[:41]:<42}  ERROR {t['error']}  total={t.get('total')}")
            continue
        print(
            f"{uc:<5}{name[:41]:<42}"
            f"{t.get('primary','-'):>9}{t.get('detect','-'):>8}"
            f"{t.get('judge','-'):>8}{t.get('regenerate','-'):>9}{t.get('total','-'):>9}"
        )
    print("-" * 100)
    # aggregate totals per UC
    for uc in ucs:
        tots = [t["total"] for u, n, t in rows if u == uc and "total" in t and "error" not in t]
        regens = [n for u, n, t in rows if u == uc and "regenerate" in t]
        if tots:
            tots_sorted = sorted(tots)
            print(
                f"{uc}: n={len(tots)}  min={tots_sorted[0]}  "
                f"median={tots_sorted[len(tots_sorted)//2]}  max={tots_sorted[-1]}  "
                f"mean={sum(tots)//len(tots)}  regenerated={len(regens)}"
            )


if __name__ == "__main__":
    main()
