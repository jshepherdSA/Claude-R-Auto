#!/usr/bin/env python3
"""
Xavier monthly report orchestrator.

Usage:
    # Pull from Whatagraph:
    python run.py --month 2026-07 --source whatagraph

    # Or from a manual 8-tab export + Google CSV folder:
    python run.py --month 2026-07 --source xlsx \
        --ttd-xlsx path/to/ttd.xlsx --gads-csv-dir path/to/google_csvs/

Produces (in output/):
    xavier_<month>_ttd_output.json         (TTD_Output rows)
    xavier_<month>_geography.json          (Geography_Top_Cities sections)
    xavier_<month>_google_output.json      (Google_Output rows)

The PPTX population steps (populate_ttd_slides, populate_google_slides) run
only when a real template is present — see those modules. Data assembly runs
regardless, so you can validate the numbers before touching slides.
"""
import argparse
import json
import sys
from calendar import monthrange
from pathlib import Path

import yaml

SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # scripts/ on path

from xavier.adapters.whatagraph import WhatagraphAdapter
from xavier.adapters.uploaded_xlsx import UploadedXlsxAdapter
from xavier.builders.build_ttd_output import build_ttd_output
from xavier.builders.build_geography import build_geography
from xavier.builders.build_google_output import build_google_output

OUTPUT_DIR = Path("output")


def month_bounds(month):
    y, m = (int(x) for x in month.split("-"))
    return f"{month}-01", f"{month}-{monthrange(y, m)[1]:02d}"


def load_config():
    path = SKILL_ROOT / "references" / "clients" / "xavier.yaml"
    return yaml.safe_load(path.read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", required=True, help="YYYY-MM")
    ap.add_argument("--source", choices=["whatagraph", "xlsx"], default="whatagraph")
    ap.add_argument("--ttd-xlsx")
    ap.add_argument("--gads-csv-dir")
    args = ap.parse_args()

    config = load_config()
    date_from, date_till = month_bounds(args.month)

    if args.source == "whatagraph":
        adapter = WhatagraphAdapter(config, date_from, date_till)
    else:
        if not args.ttd_xlsx:
            sys.exit("--ttd-xlsx is required with --source xlsx")
        adapter = UploadedXlsxAdapter(config, date_from, date_till, args.ttd_xlsx, args.gads_csv_dir)

    OUTPUT_DIR.mkdir(exist_ok=True)

    print("Building TTD_Output...")
    ttd = build_ttd_output(adapter, config)
    (OUTPUT_DIR / f"xavier_{args.month}_ttd_output.json").write_text(json.dumps(ttd, indent=2, default=str))
    active = [r for r in ttd if not r.get("_inactive")]
    inactive = [r for r in ttd if r.get("_inactive")]
    print(f"  {len(active)} active, {len(inactive)} inactive campaigns")

    print("Building Geography_Top_Cities...")
    order = [r["Campaign"] for r in active]
    geo = build_geography(adapter, config, order)
    (OUTPUT_DIR / f"xavier_{args.month}_geography.json").write_text(json.dumps(geo, indent=2, default=str))
    print(f"  {sum(len(v) for v in geo.values())} campaigns across {len(geo)} sections")

    print("Building Google_Output...")
    gads = build_google_output(adapter, config)
    (OUTPUT_DIR / f"xavier_{args.month}_google_output.json").write_text(json.dumps(gads, indent=2, default=str))
    print(f"  {len(gads)} Google campaigns")

    print("\nData assembly complete. Review the JSON in output/ before running slide population.")


if __name__ == "__main__":
    main()
