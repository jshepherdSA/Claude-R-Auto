# xavier-reporting skill

Deterministic Python pipeline for Xavier University's monthly TTD (Display) +
Google Ads report. Converts the "TTD Prompt Workflow v3.0" logic into fixed
code, with data pulled through a swappable adapter (Whatagraph now).

See SKILL.md for architecture, rules, and the run command. Quick start:

```bash
cd scripts
python xavier/run.py --month 2026-07 --source whatagraph   # needs WHATAGRAPH_API_KEY
# or from a manual export:
python xavier/run.py --month 2026-07 --source xlsx --ttd-xlsx ttd.xlsx --gads-csv-dir gads/
```

## Status
- Logic layer (aggregation, Addiction Counseling merge, conversion mapping,
  rankings, formatting): built and unit-tested.
- Adapters: Whatagraph (REST) + uploaded-xlsx fallback. Report-type mappings
  confirmed against source 725979.
- Excel/data builders (TTD_Output, Geography, Google_Output): built, runs
  end-to-end, output verified against a synthetic workbook.
- PPTX builders: XML rules documented in full; splicing against the real
  Xavier_Template_2_0.pptx still to be implemented.

## Before a real run
1. Confirm TTD conversion metric external_ids on source 725979 (adapter uses
   placeholders) and Google Ads report field ids.
2. Add the real Xavier_Template_2_0.pptx to assets/templates/.
3. Implement the two populate_*.py builders against confirmed shape names.
