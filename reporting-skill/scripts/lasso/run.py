#!/usr/bin/env python3
"""
Lasso monthly report orchestrator.

    python lasso/run.py --month 2026-06 --source whatagraph   # needs WHATAGRAPH_API_KEY

Top-level deliverables (output/):
    Lasso_Report_<month>.xlsx                (Display_Output + Google_Output tabs)
    Lasso_Report_<month>.pptx                (deck, when template present)
    Lasso_Report_<month>.pdf                 (QA render, produced separately)

Debug artifacts (output/debug/):
    lasso_<month>_display_output.json
    lasso_<month>_google_output.json
"""
import argparse
import json
import sys
from calendar import monthrange
from pathlib import Path

import yaml

SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # scripts/ on path

from lasso.adapters.whatagraph import LassoWhatagraphAdapter
from lasso.builders.build_display_output import build_display_output
from lasso.builders.build_google_output import build_google_output
from lasso.builders.build_excel import build_excel
from lasso.builders.populate_slides import build_lasso_deck

OUTPUT_DIR = Path("output")
DEBUG_DIR = OUTPUT_DIR / "debug"
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]


def month_bounds(month):
    y, m = (int(x) for x in month.split("-"))
    return f"{month}-01", f"{month}-{monthrange(y, m)[1]:02d}"


def load_config():
    return yaml.safe_load((SKILL_ROOT / "references" / "clients" / "lasso.yaml").read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", required=True, help="YYYY-MM")
    ap.add_argument("--source", choices=["whatagraph"], default="whatagraph")
    args = ap.parse_args()

    config = load_config()
    date_from, date_till = month_bounds(args.month)
    month_label = f"{MONTH_NAMES[int(args.month.split('-')[1]) - 1]} {args.month.split('-')[0]}"

    adapter = LassoWhatagraphAdapter(config, date_from, date_till)
    OUTPUT_DIR.mkdir(exist_ok=True)
    DEBUG_DIR.mkdir(exist_ok=True)

    print("Building Display_Output...")
    warnings, site_warnings = [], []
    display_rows, _ = build_display_output(adapter, config, warnings, site_warnings)
    (DEBUG_DIR / f"lasso_{args.month}_display_output.json").write_text(
        json.dumps(display_rows, indent=2, default=str))
    beh = [r for r in display_rows if not r.get("_retargeting")]
    print(f"  {len(beh)} communities, "
          f"{len([r for r in beh if r.get('_unmapped')])} unmapped, "
          f"{'1 retargeting' if any(r.get('_retargeting') for r in display_rows) else 'no retargeting'}")
    for w in warnings:
        print(f"  WARNING: {w}")
    for w in site_warnings:
        print(f"  site shortfall: {w}")

    print("Building Google_Output...")
    # candidates = config communities (incl. Google-only like Muncie/Thomasville)
    # plus any display community, so every Google campaign can find its match
    config_comms = [c for comms in config.get("community_state_map", {}).values() for c in comms]
    communities = list(dict.fromkeys(config_comms + [r["Community"] for r in beh]))
    gwarn = []
    google_by_community, gmeta = build_google_output(adapter, config, communities, gwarn)
    google_rows = list(google_by_community.values())
    (DEBUG_DIR / f"lasso_{args.month}_google_output.json").write_text(
        json.dumps(google_rows, indent=2, default=str))
    print(f"  {len(google_rows)} community Google slides; "
          f"{len(gmeta['unmatched'])} unmatched Google campaigns")
    for w in gwarn:
        print(f"  WARNING: {w}")

    print("Building consolidated workbook...")
    xlsx = OUTPUT_DIR / f"Lasso_Report_{month_label.replace(' ', '_')}.xlsx"
    build_excel(display_rows, google_rows, month_label, xlsx)
    print(f"  workbook: {xlsx}")

    template = SKILL_ROOT / config["template"]["pptx_path"]
    if template.exists():
        deck = OUTPUT_DIR / f"Lasso_Report_{month_label.replace(' ', '_')}.pptx"
        print("Building deck...")
        summary = build_lasso_deck(template, display_rows, google_by_community,
                                   config, month_label, deck)
        print(f"  deck: {deck} ({summary['slides']} slides)")
        for kind, label in summary["layout"]:
            marker = {"divider": "--- ", "display": "  ", "google": "    +G "}[kind]
            print(f"    {marker}{kind}: {label}")
    else:
        print(f"\nTemplate not found at {template}; skipped deck.")

    print("\nDone. Deliverables in output/ (.xlsx, .pptx); JSON debug in output/debug/.")


if __name__ == "__main__":
    main()
