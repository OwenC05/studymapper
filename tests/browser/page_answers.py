"""The page's queries, answered by the Python client on the committed store, as JSON on stdout.

Usage: python tests/browser/page_answers.py > work/page-answers.json

check_site.cjs then runs the same queries, with the same parameters, in the page that
`python -m studymapper build-site` makes, where Relate runs compiled to WebAssembly, and compares.
"""

import json
import sys
from pathlib import Path

# Nothing is installed from the repository (see pyproject.toml), so the package is found from the clone.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studymapper import student  # noqa: E402
from studymapper.build import EXAMPLE_STORE  # noqa: E402
from studymapper.graph import QUERY_DIR, Graph  # noqa: E402


def main() -> None:
    sam = student.settings()
    names = sorted(p.stem for p in QUERY_DIR.glob("*.cypher") if not p.stem.startswith("write_"))
    with Graph(EXAMPLE_STORE, read_only=True) as graph:
        last = graph.run("MATCH (a:Attempt) RETURN a.id AS id, a.atMs AS atMs ORDER BY a.atMs DESC LIMIT 1")[0]
        params = {"student": sam["id"], "attempt": last["id"], "asOf": last["atMs"], "excluded": [],
                  "need": 3, "clear": 2, "question": sam["review"]["lastQuestion"],
                  "concept": sam["gap"], "passage": "ods-10.1",
                  # Find your own gap: Sam's wrong answers behind this concept do not lie on one chain, so
                  # find_gap_result has four rows to compare. Sam has answered every concept, so nothing is
                  # open and find_gap_next has none.
                  "target": "dijkstra-running-time"}
        results = {name: graph.run_named(name, params) for name in names}
        gap = graph.run("MATCH (c:Concept {id: $id}) RETURN c.name AS name", {"id": sam["gap"]})[0]["name"]
    json.dump({"params": params, "verdict": gap, "results": results}, sys.stdout)


if __name__ == "__main__":
    main()
