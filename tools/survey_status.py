# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""What of the hand survey (survey/measurements.yaml) is measured, and what is still open.

    uv run tools/survey_status.py          # summary per section, open items listed
    uv run tools/survey_status.py --done   # the measured items with their values

Exits 1 when an entry is malformed (missing fields, a value without `by`/`date`).
"""

import argparse
import sys
from pathlib import Path

import yaml

SURVEY = Path(__file__).resolve().parent.parent / "survey" / "measurements.yaml"
FIELDS = ("id", "what", "model", "value", "by", "date")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--done", action="store_true", help="list the measured items instead of the open ones")
    a = ap.parse_args()
    data = yaml.safe_load(SURVEY.read_text())
    errors, total, measured = [], 0, 0
    for section, items in data.items():
        done = [i for i in items if i.get("value") is not None]
        total += len(items)
        measured += len(done)
        print(f"{section:10s} {len(done):3d} / {len(items):3d} measured")
        for i in items:
            missing = [f for f in FIELDS if f not in i]
            if missing:
                errors.append(f"{i.get('id', '?')}: missing {', '.join(missing)}")
            if i.get("value") is not None and not (i.get("by") and i.get("date")):
                errors.append(f"{i['id']}: a value needs `by` and `date`")
            show = (i.get("value") is not None) if a.done else (i.get("value") is None)
            if show:
                extra = f" = {i['value']} ({i['by']}, {i['date']})" if a.done else ""
                print(f"    {i['id']}{extra}")
    print(f"\n{measured} of {total} measured")
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
