---
name: xavier-reporting
description: Generate Xavier University's monthly TTD (Display) and Google Ads report — TTD_Output and Geography_Top_Cities Excel tabs, Google_Output, and the populated PowerPoint deck — from Whatagraph data (source 725979 TTD, 725978 Google Ads) via deterministic Python. Use whenever the user asks to build, generate, run, or update the Xavier monthly report, pull Xavier TTD/Google Ads data, or troubleshoot the Xavier reporting pipeline, campaign ranking, conversion mapping, or slide population.
---

# Xavier Reporting (deterministic)

Converts the "Xavier University — TTD Prompt Workflow v3.0" logic into fixed
Python. Data comes through a swappable adapter (Whatagraph now; the interface
makes moving to another API/MCP later a one-file change). No per-run AI
judgment in the data path — the rules below are all encoded in code.

## Architecture

```
scripts/xavier/
  run.py                     orchestrator (pick adapter, run builders)
  adapters/
    base.py                  the data interface (8 TTD + 3 Google methods)
    whatagraph.py            pulls from Whatagraph REST (source 725979 / 725978)
    uploaded_xlsx.py         fallback: reads the 8-tab .xlsx + Google CSVs
  transforms/                the business logic (source-agnostic)
    aggregate.py             ad-group→campaign agg + Addiction Counseling merge
    conversions.py           conversion-slot naming + canonical campaign names
    rankings.py              top creatives/days/times/browsers/device/sites
    formatting.py            hour→12h, CTR/CPC, chronological sorting
  builders/
    build_ttd_output.py      Prompt 1 Part A  → TTD_Output rows
    build_geography.py       Prompt 1 Part B  → Geography_Top_Cities sections
    build_google_output.py   Prompt 3         → Google_Output rows
    populate_ttd_slides.py   Prompt 2         → Display slides (XML rules inside)
    populate_google_slides.py Prompt 4        → Google slides + donut
references/clients/xavier.yaml   all config: source IDs, report-type map,
                                 conversion table, ranking + merge rules
```

## Running

```bash
cd scripts
python xavier/run.py --month 2026-07 --source whatagraph      # needs WHATAGRAPH_API_KEY
# or from a manual export:
python xavier/run.py --month 2026-07 --source xlsx --ttd-xlsx ttd.xlsx --gads-csv-dir gads/
```

Data assembly writes JSON to `output/`; review the numbers there before
running slide population. Then convert to PDF + render JPEGs for visual QA
(soffice --headless --convert-to pdf; pdftoppm -jpeg -r 130).

## Report-type mapping (confirmed against source 725979)

The document's 8 tabs collapse to 5 Whatagraph queries:
- Campaign_data + Creatives_data → `ad_group_performance` (campaign / creative)
- Day_data + Hour_data → `time_of_day` (day_of_week / report_hour_utc)
- Browser_data + Device_data → `browser` (browser / device_type)
- Inventory_data → `site`
- Geo_data → `geo`

## Firm rules (encoded — do not re-derive)

- **CTR = clicks ÷ impressions per period**, never blended.
- **Addiction Counseling**: fuzzy-merge all Targeting/Retargeting variants into
  one "Addiction Counseling" campaign BEFORE any aggregation/ranking.
- **Inactive campaign**: impressions, clicks, AND conversions all 0 → mark
  INACTIVE, skip from both tabs and from slides.
- **Site ranking**: exclude `[tail aggregate]`, pure-numeric sites,
  reverse-domain bundle IDs, and rows with a non-empty App Name; combine
  same-domain variants (yahoo.com + mail.yahoo.com → "Yahoo"); rank by
  conversions, then clicks, then impressions; top 5.
- **Canonical names**: TTD_Output column A uses the mapping-table display
  name (e.g. "Occupational Therapy (OTD)", "eLearning Design"), not the raw
  TTD campaign name.
- **Conversion slots**: data position is fixed (01→Conv_01…); per-campaign
  labels come from the conversion_mapping in xavier.yaml.

## PPTX population — the critical XML rules live in the builder docstrings

`populate_ttd_slides.py` and `populate_google_slides.py` carry the full,
non-negotiable XML rules (runs before `<a:endParaRPr>`; reverse-order splicing
of identical empty cells by regex offset; `<p:txBody>` not `<a:txBody>`; the
donut being a `<p:sp>` custGeom+blipFill via rId8; ampersand escaping without
double-escaping bullet char refs; the Canva header-indent fix; TextBox 13
widening). Read those before touching a template, and always confirm shape
names first with the pptx skill's `unpack.py`.

## What still needs wiring before a real run

1. Confirm the TTD conversion metric external_ids on source 725979
   (the adapter uses placeholder ids `conv_01`… — verify via
   list_dimensions_and_metrics) and the Google Ads report-type field ids.
2. Drop the real `Xavier_Template_2_0.pptx` into `assets/templates/`.
3. Implement the two `populate_*` builders against the confirmed shape names
   (the ordering, headers, donut generation, and data are ready; only the XML
   splicing remains).
