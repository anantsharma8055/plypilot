"""Scores PlyPilot against labelled orders.

  uv run python eval/run_eval.py                 # current mode (offline or SIE, rule parser or Claude)
  uv run python eval/run_eval.py --no-abstain    # baseline: always take the top candidate, never ask

Metrics
  decision accuracy      final call (ready / partial / hold / clarify) matches the label
  line accuracy          each expected line got the right SKU (and qty where labelled)
  confidently wrong      a line marked "matched" to the WRONG SKU: the failure that costs money
  correct abstentions    lines labelled ambiguous/not_found where the agent asked or refused
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["PLYPILOT_DATA"] = "demo"  # the eval cases are written against the demo catalogue
from app import matcher, pipeline, sie  # noqa: E402
from app.catalogue import BY_SKU  # noqa: E402


def no_abstain_patch():
    """Baseline: whenever several SKUs fit, silently pick the first one."""
    orig_ply, orig_hw = matcher.match_ply, matcher.match_hardware

    def force(res):
        if res.status != "matched" and res.candidates and res.candidates[0].get("sku"):
            res.status, res.sku, res.confidence = "matched", res.candidates[0]["sku"], 0.5
        return res

    pipeline.match_ply = lambda line, cust, trace=None: force(orig_ply(line, cust, trace))
    pipeline.match_hardware = lambda line, trace=None: force(orig_hw(line, trace))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-abstain", action="store_true")
    ap.add_argument("--file", default=str(ROOT / "eval" / "orders.jsonl"))
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp())
    pipeline.ORDERS_DIR = tmp / "orders"
    matcher.ALIAS_FILE = tmp / "aliases.json"
    if args.no_abstain:
        no_abstain_patch()

    cases = [json.loads(l) for l in Path(args.file).read_text().splitlines() if l.strip()]
    dec_ok = line_total = line_ok = wrong = abst_total = abst_ok = 0
    failures, times, llm_errors, llm_used = [], [], 0, set()
    for c in cases:
        t0 = time.perf_counter()
        r = pipeline.process(text=c["text"], customer_id=c["customer_id"])
        times.append(time.perf_counter() - t0)
        for st in r["trace"]:
            if st["stage"] == "interpret" and st.get("mode") == "llm":
                if st.get("fallback") == "rule-parser":
                    llm_errors += 1
                elif st.get("error"):
                    pass  # quota switch to another Gemini model; the next step records which one answered
                else:
                    llm_used.add(st["model"])
        dec_ok += r["decision"] == c["decision"]
        if r["decision"] != c["decision"]:
            failures.append(f"{c['id']}: decision {r['decision']} != {c['decision']} ({'; '.join(r['reasons'][:2])})")
        got = [l for l in r["lines"]]
        for exp in c["lines"]:
            if "expect" in exp:  # should abstain
                abst_total += 1
                hit = any(l["match"]["status"] == exp["expect"] or
                          (exp["expect"] == "not_found" and l["match"]["status"] != "matched") for l in got)
                abst_ok += hit
                wrong += any(l["match"]["status"] == "matched" for l in got if l["kind"] == "ply" or exp["expect"] == "ambiguous") and not hit
                if not hit:
                    failures.append(f"{c['id']}: expected {exp['expect']}, got {[l['match']['status'] for l in got]}")
                continue
            line_total += 1
            want = exp["sku"]
            m = next((l for l in got if l.get("sku") == want), None)
            ok = m is not None and ("qty" not in exp or abs(m["qty"] - exp["qty"]) < 1e-6)
            line_ok += ok
            if not ok:
                same_family = [l for l in got if l.get("sku") and BY_SKU[l["sku"]].category == BY_SKU[want].category
                               and l["sku"] not in {e.get("sku") for e in c["lines"]}]
                wrong += len(same_family)
                failures.append(f"{c['id']}: wanted {want} x{exp.get('qty', '?')}, got "
                                f"{[(l.get('sku'), l.get('qty'), l['match']['status']) for l in got]}")

    n = len(cases)
    print(f"mode: SIE={sie.mode()}  parser={', '.join(sorted(llm_used)) or 'rules'}"
          f"  abstention={'OFF (baseline)' if args.no_abstain else 'on'}")
    print(f"orders:                {n}")
    if llm_errors:
        print(f"LLM FAILED on {llm_errors}/{n} orders (rule parser used instead): numbers mix both")
    print(f"decision accuracy:     {dec_ok}/{n} = {dec_ok / n:.0%}")
    print(f"line accuracy:         {line_ok}/{line_total} = {line_ok / max(1, line_total):.0%}")
    print(f"correct abstentions:   {abst_ok}/{abst_total}")
    print(f"confidently wrong:     {wrong}")
    print(f"median time / order:   {sorted(times)[n // 2] * 1000:.0f} ms")
    if failures:
        print("\nfailures:")
        for f in failures:
            print("  -", f)


if __name__ == "__main__":
    main()
