"""The Python client's answers to the browser-build case, as JSON on stdout.

Usage: python tests/browser/python_answers.py tests/browser/case.json > work/python-answers.json
"""

import json
import sys

import relate


def main(case_path: str) -> None:
    with open(case_path, encoding="utf-8") as fh:
        case = json.load(fh)
    db = relate.connect(":memory:")
    for step in case["seed"]:
        db.execute(step["q"], step.get("p") or None)
    results = {}
    for name, query in case["queries"].items():
        try:
            results[name] = [dict(row) for row in db.execute(query, case["params"]).fetchall()]
        except relate.Error as error:
            results[name] = {"error": str(error)}
    db.close()
    json.dump({"engine": f"relate-db {relate.__version__}", "results": results}, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1])
