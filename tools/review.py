"""How the example's concept map is checked: draw links or concepts at random, write the packets the
reviewers read, and count their answers into data/review/.

Run from the root of the clone, once the map's answers are recorded. Every draw is seeded.

A check of links (data/review/links-<n>.json):

    uv run --locked python -I tools/review.py plan PLAN.json --size 80 --seed 20261207 \\
        [--dropped-from OLD.json --dropped-label "<which map>" --dropped-size 40 --dropped-seed 20261208]
    uv run --locked python -I tools/review.py packets PLAN.json FOLDER
    uv run --locked python -I tools/review.py tally PLAN.json --out data/review/links-2.json \\
        --answers a=A1.json,A2.json b=... c=... --reviewers '{"a": "<model>", ...}' --independence "..." --map "..."

``plan`` draws a random sample of the map's links (the draw ``python -m studymapper review-sample`` prints).
Given an earlier map's links (OLD.json, {"links": [{"from", "to", "kind", "quote", "passageId"}, ...]}), it
also draws from the links that map had and this one does not, and puts both in a random order, so a reviewer
cannot tell which a link is. ``packets`` cuts the plan into packets of 40. Each reviewer answers
{"links": [{"n", "from", "to", "verdict": "right" or "wrong", "sure", "quoteShowsIt", "reason"}, ...]}, and
the majority of three decides.

A check of recall (data/review/recall-<n>.json):

    uv run --locked python -I tools/review.py recall-packet PACKET.md --size 20 --seed 20261210
    uv run --locked python -I tools/review.py recall-tally --size 20 --seed 20261210 --out data/review/recall-1.json \\
        --answers a=A.json b=B.json c=C.json --reviewers '{...}' --independence "..." [--compare OLD.json --compare-label "..."]

For each drawn concept, each reviewer lists the earlier concepts it needs first:
{"concepts": [{"n", "id", "needs": ["<id>", ...], "reason"}, ...]}. What at least two list is the reference;
the tally counts how many of those the map links to directly, and how many it reaches along links in use.
tests/test_store.py checks every count against the files, the store and the README.
"""

from __future__ import annotations

import argparse
import datetime
import io
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from studymapper import extract, model  # noqa: E402
from studymapper.build import SOURCES_DIR  # noqa: E402
from studymapper.ingest import read_course  # noqa: E402

LABELS = ("a", "b", "c")

# The rule each reviewer of links was given, word for word.
RULE = (
    "Right: a student who does not yet understand B would have real trouble understanding A as this course "
    "presents it, because A is defined in terms of B, is built from B or calls it, is analysed using B, or the "
    "passages that teach A rely on B without explaining it again. Wrong, if any of these holds: B appears in the "
    "text about A only in passing (a comparison, a contrast, an aside, a note on history, or a pointer to another "
    "chapter), and A can be understood without B; the dependency runs the other way (B needs A); what needs B is "
    "something else in the passage, not A as named and summarised; A and B are related, but neither needs the "
    "other. The link is judged, not its quote; the proposed kind does not change the verdict."
)

# The rule each reviewer of recall was given, word for word: the same test, asked of every earlier concept.
RECALL_RULE = (
    "A needs B first when a student who does not yet understand B would have real trouble understanding A as this "
    "course presents it, because A is defined in terms of B, is built from B or calls it, is analysed using B, or "
    "the passages that teach A rely on B without explaining it again. Not when B appears in the text about A only "
    "in passing (a comparison, a contrast, an aside, a note on history, or a pointer to another chapter) and A can "
    "be understood without B; when the dependency runs the other way (B needs A); when what needs B is something "
    "else in the passage, not A as named and summarised; or when A and B are related but neither needs the other. "
    "List what A needs directly, not what it needs only because something on the list needs it."
)

CHECKED_BY = ("Three reviews by Claude models, run with Claude Code at the author's request, so this is a model's "
              "check and not a person's. Each reviewer read the same packet, made by tools/review.py, and the same "
              "rule, without seeing the other reviews. The majority decides.")


class Context:
    """The course and its map, as build-example makes them from the recorded answers."""

    def __init__(self) -> None:
        self.course = read_course(SOURCES_DIR)
        self.books = json.loads((SOURCES_DIR / "course.json").read_text(encoding="utf-8")).get("books", {})
        self.cmap = extract.build_map(self.course, client=None, log=lambda *_: None)
        self.concepts = {c.id: c for c in self.cmap.concepts}
        self.modules = {m.id: m for m in self.course.modules}
        self.passages = {p.id: p for p in self.course.passages()}
        self.home = {p.id: m for m in self.course.modules for p in m.passages}
        self.introducing: Dict[str, int] = {}
        for c in self.cmap.concepts:
            self.introducing[c.passage_id] = self.introducing.get(c.passage_id, 0) + 1

    def where(self, passage_id: str) -> str:
        module = self.home[passage_id]
        book = self.books.get(module.book, {})
        source = f" of {book['title']}" if book.get("title") else ""
        author = f", by {book['author']}" if book.get("author") else ""
        return f'{passage_id} ("{self.passages[passage_id].heading}", in module "{module.title}"{source}{author})'

    def teaching(self, concept_id: str) -> List[str]:
        concept = self.concepts[concept_id]
        return [p.id for p in extract.span(self.modules[concept.module_id], concept, self.introducing)]

    def passage_blocks(self, ids: List[str]) -> List[str]:
        out: List[str] = []
        for pid in ids:
            out += [f"----- begin passage {self.where(pid)} -----", self.passages[pid].text,
                    f"----- end passage {pid} -----", ""]
        return out


def wilson(k: int, n: int, z: float = 1.96) -> List[float]:
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(centre - half, 3), round(centre + half, 3)]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def read_answers(spec: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """``a=x.json,y.json b=... c=...``: each reviewer's entries, from one or more files in order."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for item in spec:
        label, _, files = item.partition("=")
        if label not in LABELS or not files:
            sys.exit(f"--answers: expected a=FILE[,FILE...], got {item!r}")
        out[label] = []
        for name in files.split(","):
            data = json.loads(Path(name).read_text(encoding="utf-8"))
            out[label] += data.get("links", data.get("concepts", []))
    if sorted(out) != list(LABELS):
        sys.exit("--answers: give a, b and c")
    return out


def today() -> str:
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def prompt_text(path: Optional[str]) -> Optional[str]:
    """The reviewers' prompt, as kept in the record: without the paragraph about this machine's hooks, and with
    the clone's folder written as <clone>."""
    if not path:
        return None
    paragraphs = Path(path).read_text(encoding="utf-8").strip().split("\n\n")
    kept = "\n\n".join(p for p in paragraphs if not p.startswith("A hook in this project"))
    return kept.replace(str(ROOT) + "\\", "<clone>\\").replace(str(ROOT), "<clone>")


# ----- links -------------------------------------------------------------------------------------

def cmd_plan(args: argparse.Namespace) -> int:
    ctx = Context()
    sample = extract.review_sample(ctx.cmap.links, args.size, args.seed)
    entries = [{"set": "sample", "from": l.source, "to": l.target, "kind": l.kind, "quote": l.quote,
                "passageId": l.passage_id} for l in sample]
    dropped = None
    if args.dropped_from:
        old = json.loads(Path(args.dropped_from).read_text(encoding="utf-8"))["links"]
        now = {(l.source, l.target) for l in ctx.cmap.links}
        gone = sorted((l for l in old if (l["from"], l["to"]) not in now), key=lambda l: (l["from"], l["to"]))
        drawn = random.Random(args.dropped_seed).sample(gone, min(args.dropped_size, len(gone)))
        entries += [{"set": "dropped", "from": l["from"], "to": l["to"], "kind": l["kind"], "quote": l["quote"],
                     "passageId": l["passageId"]} for l in drawn]
        dropped = {"size": len(drawn), "of": len(gone), "seed": args.dropped_seed, "from": args.dropped_label,
                   "earlierLinks": len(old)}
        random.Random(args.order_seed).shuffle(entries)
    for n, entry in enumerate(entries, start=1):
        entry["n"] = n
        entry["packet"] = (n - 1) // args.packet_size + 1
    plan = {"sample": {"size": len(sample), "of": len(ctx.cmap.links), "seed": args.seed},
            "dropped": dropped, "orderSeed": args.order_seed if dropped else None,
            "packetSize": args.packet_size, "links": entries}
    write_json(Path(args.out), plan)
    print(f"{len(sample)} of {len(ctx.cmap.links)} links drawn with seed {args.seed}"
          + (f", and {dropped['size']} of the {dropped['of']} links the earlier map had and this one does not"
             if dropped else "") + f"; {entries[-1]['packet']} packets.")
    return 0


def cmd_packets(args: argparse.Namespace) -> int:
    ctx = Context()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    total = len(ctx.cmap.concepts)
    folder = Path(args.folder)
    numbers = sorted({e["packet"] for e in plan["links"]})
    for number in numbers:
        items = [e for e in plan["links"] if e["packet"] == number]
        if plan["dropped"]:
            intro = (f"Course: {ctx.course.title}. Its concept map has {total} concepts. Its links were proposed "
                     f"twice, by two versions of the step that proposes them, and the {len(plan['links'])} links "
                     "in these packets were drawn at random from what either version proposed and put in a random "
                     f"order. This packet holds {len(items)} of them. Concepts are numbered in the order the "
                     "course introduces them.")
        else:
            intro = (f"Course: {ctx.course.title}. Its concept map has {total} concepts and {plan['sample']['of']} "
                     f"prerequisite links; these {len(items)} links were drawn from them at random (seed "
                     f"{plan['sample']['seed']}). Concepts are numbered in the order the course introduces them.")
        lines = [f"# Review packet{'' if len(numbers) == 1 else f' {number} of {len(numbers)}'}: "
                 f"{len(items)} prerequisite links", "", intro, "",
                 'Each item reads "A needs B". Part 2 prints in full every passage that teaches an A, and Part 3 '
                 "every passage that introduces a B (when Part 2 does not already have it). Passages are referred "
                 "to by id.", "", "## Part 1: the links", ""]
        teaching: List[str] = []
        introducing_b: List[str] = []
        for e in items:
            a, b = ctx.concepts[e["from"]], ctx.concepts[e["to"]]
            taught_by = ctx.teaching(a.id)
            teaching += [p for p in taught_by if p not in teaching]
            if b.passage_id not in introducing_b:
                introducing_b.append(b.passage_id)
            words = f', with the words: "{b.quote}"' if b.quote else ""
            lines += [
                f"### {e['n']}. {a.name} needs {b.name}", "",
                f"- A: {a.name} (id `{a.id}`), concept {a.position} of {total}. {a.summary}",
                f"  - Introduced in {ctx.where(a.passage_id)}. Passages that teach A: {', '.join(taught_by)}.",
                f"- B: {b.name} (id `{b.id}`), concept {b.position} of {total}. {b.summary}",
                f"  - Introduced in {ctx.where(b.passage_id)}{words}.",
                f"- Proposed kind: {e['kind']}",
                f'- Quote offered for the link, from {e["passageId"]}: "{e["quote"]}"', "",
            ]
        lines += ["## Part 2: the passages that teach each A", ""] + ctx.passage_blocks(teaching)
        lines += ["## Part 3: the passages that introduce each B", ""]
        lines += ctx.passage_blocks([p for p in introducing_b if p not in teaching])
        out = folder / f"packet-{number}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8", newline="\n") as handle:  # Path.write_text takes no newline on 3.9
            handle.write("\n".join(lines).rstrip() + "\n")
        print(f"{out}: links {items[0]['n']} to {items[-1]['n']}, {sum(len(l.split()) for l in lines)} words")
    return 0


def summary(links: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(links)
    right = sum(l["verdict"] == "right" for l in links)
    return {"right": right, "wrong": n - right, "unanimous": sum(len(set(l["votes"].values())) == 1 for l in links),
            "wilson95": wilson(right, n)}


def cmd_tally(args: argparse.Namespace) -> int:
    ctx = Context()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    sample = extract.review_sample(ctx.cmap.links, plan["sample"]["size"], plan["sample"]["seed"])
    if {(l.source, l.target) for l in sample} != {(e["from"], e["to"]) for e in plan["links"] if e["set"] == "sample"}:
        sys.exit("The plan's sample is not the current map's: was the map rebuilt since the plan was drawn?")
    answers = read_answers(args.answers)
    for label, entries in answers.items():
        if len(entries) != len(plan["links"]):
            sys.exit(f"reviewer {label}: {len(entries)} entries, expected {len(plan['links'])}")
        for entry, e in zip(entries, plan["links"]):
            if (entry.get("n"), entry.get("from"), entry.get("to")) != (e["n"], e["from"], e["to"]):
                sys.exit(f"reviewer {label}, entry {entry.get('n')}: {entry.get('from')} -> {entry.get('to')} "
                         f"does not match link {e['n']}, {e['from']} -> {e['to']}")
            if entry.get("verdict") not in ("right", "wrong") or not isinstance(entry.get("sure"), bool) \
                    or not isinstance(entry.get("quoteShowsIt"), bool) or not str(entry.get("reason", "")).strip():
                sys.exit(f"reviewer {label}, entry {e['n']}: a field is missing or malformed: {entry}")

    links = []
    for i, e in enumerate(plan["links"]):
        votes = {label: answers[label][i]["verdict"] for label in LABELS}
        links.append({
            "n": e["n"], "set": e["set"], "from": e["from"], "to": e["to"], "kind": e["kind"],
            "quote": e["quote"], "passageId": e["passageId"],
            "verdict": "right" if sum(v == "right" for v in votes.values()) >= 2 else "wrong",
            "votes": votes,
            "notSure": [label for label in LABELS if not answers[label][i]["sure"]],
            "quoteShowsIt": {label: answers[label][i]["quoteShowsIt"] for label in LABELS},
            "reasons": {label: answers[label][i]["reason"].strip() for label in LABELS},
        })
    record: Dict[str, Any] = {
        "about": "Verdicts on a random sample of the prerequisite links in the example's concept map, the map "
                 f"made by {args.map}. build-example reads each verdict: a link judged wrong stays in the store, "
                 "marked rejected, so the trace back no longer follows it.",
        "checkedBy": CHECKED_BY + " The links were proposed by " + model_of("prerequisites") + ".",
        "reviewers": json.loads(args.reviewers),
        "independence": args.independence,
        "date": today(),
        "sample": dict(plan["sample"], command=f"python -m studymapper review-sample --size {plan['sample']['size']} "
                                               f"--seed {plan['sample']['seed']}"),
        "rule": RULE,
        "prompt": prompt_text(args.prompt),
        "result": summary([l for l in links if l["set"] == "sample"]),
    }
    if plan["dropped"]:
        record["dropped"] = dict(plan["dropped"], orderSeed=plan["orderSeed"],
                                 about="Links that the earlier map had and this one does not, mixed blind into "
                                       "the same packets: how many of them were right estimates what the "
                                       "change of prompt lost.")
        record["droppedResult"] = summary([l for l in links if l["set"] == "dropped"])
    record["links"] = links
    write_json(Path(args.out), record)

    names = {c.id: c.name for c in ctx.cmap.concepts}
    for name in ("result", "droppedResult"):
        if name in record:
            r = record[name]
            n = r["right"] + r["wrong"]
            print(f"{name}: {r['right']} of {n} right by majority ({r['right'] / n:.0%}; 95% interval "
                  f"{r['wilson95'][0]:.0%} to {r['wilson95'][1]:.0%}); {r['unanimous']} unanimous.")
    for label in LABELS:
        print(f"reviewer {label}: {sum(answers[label][i]['verdict'] == 'right' for i in range(len(links)))} right")
    for l in links:
        if l["verdict"] == "wrong" or len(set(l["votes"].values())) > 1:
            tag = ("WRONG" if l["verdict"] == "wrong" else "right, split") + f", {l['set']}"
            print(f"\n{l['n']:3}. [{tag}] {names[l['from']]} needs {names[l['to']]}  votes {l['votes']}")
            for label, reason in l["reasons"].items():
                print(f"     {label}: {reason}")
    return 0


def model_of(job: str) -> str:
    """The model that answered a job's requests, from their recordings."""
    found = {json.loads(p.read_text(encoding="utf-8"))["answeredBy"]
             for p in (model.RECORDINGS_DIR / job).glob("*.json")}
    return ", ".join(sorted(found))


# ----- recall ------------------------------------------------------------------------------------

def recall_draw(ctx: Context, size: int, seed: int) -> List[extract.Concept]:
    pool = sorted(c.id for c in ctx.cmap.concepts if c.position > 1)
    drawn = random.Random(seed).sample(pool, min(size, len(pool)))
    return sorted((ctx.concepts[cid] for cid in drawn), key=lambda c: c.position)


def cmd_recall_packet(args: argparse.Namespace) -> int:
    ctx = Context()
    drawn = recall_draw(ctx, args.size, args.seed)
    total = len(ctx.cmap.concepts)
    lines = [f"# Recall packet: {len(drawn)} concepts", "",
             f"Course: {ctx.course.title}. Its concept map has {total} concepts, numbered in the order the course "
             f"introduces them; Part 1 lists them all. {len(drawn)} of them were drawn at random (seed {args.seed}). "
             "Part 2 gives each drawn concept and the passages that teach it, and Part 3 prints those passages in "
             "full. For each drawn concept, the earlier concepts are the ones numbered before it.", "",
             "## Part 1: all the concepts", ""]
    for c in ctx.cmap.concepts:
        lines.append(f"{c.position}. {c.name} (id `{c.id}`). {c.summary}")
    lines += ["", "## Part 2: the drawn concepts", ""]
    shown: List[str] = []
    for n, c in enumerate(drawn, start=1):
        taught_by = ctx.teaching(c.id)
        shown += [p for p in taught_by if p not in shown]
        lines += [f"### {n}. {c.name} (id `{c.id}`), concept {c.position} of {total}", "",
                  f"- {c.summary}",
                  f"- Introduced in {ctx.where(c.passage_id)}. Passages that teach it: {', '.join(taught_by)}.",
                  f"- Its earlier concepts: numbers 1 to {c.position - 1} in Part 1.", ""]
    lines += ["## Part 3: the passages", ""] + ctx.passage_blocks(shown)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:  # Path.write_text takes no newline on 3.9
        handle.write("\n".join(lines).rstrip() + "\n")
    print(f"{out}: {len(drawn)} concepts, {len(shown)} passages, {sum(len(l.split()) for l in lines)} words")
    return 0


def reach(links: List[Tuple[str, str]], start: str) -> Set[str]:
    """Every concept reachable from ``start`` along the given links."""
    out: Dict[str, List[str]] = {}
    for a, b in links:
        out.setdefault(a, []).append(b)
    seen: Set[str] = set()
    todo = [start]
    while todo:
        for b in out.get(todo.pop(), []):
            if b not in seen:
                seen.add(b)
                todo.append(b)
    return seen


def cmd_recall_tally(args: argparse.Namespace) -> int:
    ctx = Context()
    drawn = recall_draw(ctx, args.size, args.seed)
    answers = read_answers(args.answers)
    ignored: Dict[int, Dict[str, List[str]]] = {}  # per entry, per reviewer: listed ids that are not earlier concepts
    for label, entries in answers.items():
        if len(entries) != len(drawn):
            sys.exit(f"reviewer {label}: {len(entries)} entries, expected {len(drawn)}")
        for n, (entry, c) in enumerate(zip(entries, drawn), start=1):
            if (entry.get("n"), entry.get("id")) != (n, c.id):
                sys.exit(f"reviewer {label}, entry {n}: {entry.get('id')} is not concept {c.id}")
            needs = entry.get("needs")
            if not isinstance(needs, list) or not str(entry.get("reason", "")).strip():
                sys.exit(f"reviewer {label}, entry {n}: a field is missing or malformed: {entry}")
            bad = [b for b in needs if b not in ctx.concepts or ctx.concepts[b].position >= c.position]
            if bad:  # the task allows only earlier concepts; left out, and kept in the record
                print(f"reviewer {label}, entry {n} ({c.id}): left out {bad}, not concepts before it")
                ignored.setdefault(n, {})[label] = bad
                entry["needs"] = [b for b in needs if b not in bad]

    active = [(l.source, l.target) for l in ctx.cmap.links if l.status == "active"]
    direct = set(active)
    earlier: Optional[List[Tuple[str, str]]] = None
    if args.compare:
        earlier = [(l["from"], l["to"]) for l in json.loads(Path(args.compare).read_text(encoding="utf-8"))["links"]
                   if l.get("status", "active") == "active"]
    concepts = []
    for i, c in enumerate(drawn):
        lists = {label: sorted(set(answers[label][i]["needs"]), key=lambda b: ctx.concepts[b].position)
                 for label in LABELS}
        reference = sorted({b for b in ctx.concepts if sum(b in lists[label] for label in LABELS) >= 2},
                           key=lambda b: ctx.concepts[b].position)
        reached = reach(active, c.id)
        row: Dict[str, Any] = {
            "n": i + 1, "id": c.id, "lists": lists, "reference": reference,
            "linked": [b for b in reference if (c.id, b) in direct],
            "reached": [b for b in reference if b in reached],
            "reasons": {label: answers[label][i]["reason"].strip() for label in LABELS},
        }
        if earlier is not None:
            before = reach(earlier, c.id)
            row["linkedBefore"] = [b for b in reference if (c.id, b) in set(earlier)]
            row["reachedBefore"] = [b for b in reference if b in before]
        if i + 1 in ignored:
            row["leftOut"] = ignored[i + 1]
        concepts.append(row)

    def total(key: str) -> int:
        return sum(len(r[key]) for r in concepts)

    result: Dict[str, Any] = {"reference": total("reference"), "linked": total("linked"), "reached": total("reached"),
                              "listedByAny": sum(len(set().union(*r["lists"].values())) for r in concepts)}
    if earlier is not None:
        result.update(linkedBefore=total("linkedBefore"), reachedBefore=total("reachedBefore"))
    record = {
        "about": "A check of recall: for concepts drawn at random, three reviewers each listed the earlier concepts "
                 "a student must understand first; what at least two listed is the reference. 'linked' counts the "
                 "reference concepts the map links to directly, and 'reached' those it reaches along links in use, "
                 "which is what the trace back follows.",
        "checkedBy": CHECKED_BY,
        "reviewers": json.loads(args.reviewers),
        "independence": args.independence,
        "date": today(),
        "draw": {"size": len(drawn), "of": sum(1 for c in ctx.cmap.concepts if c.position > 1), "seed": args.seed,
                 "command": f"python -I tools/review.py recall-packet PACKET.md --size {args.size} --seed {args.seed}"},
        "compare": args.compare_label if earlier is not None else None,
        "rule": RECALL_RULE,
        "prompt": prompt_text(args.prompt),
        "result": result,
        "concepts": concepts,
    }
    write_json(Path(args.out), record)
    print(json.dumps(result))
    names = {c.id: c.name for c in ctx.cmap.concepts}
    for r in concepts:
        missing = [names[b] for b in r["reference"] if b not in r["reached"]]
        print(f"{r['n']:2}. {names[r['id']]}: reference {len(r['reference'])}, linked {len(r['linked'])}, "
              f"reached {len(r['reached'])}" + (f"; not reached: {', '.join(missing)}" if missing else ""))
    return 0


def main(argv: List[str]) -> int:
    # Concept names hold mathematical symbols; print them even where the console's default encoding cannot.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper) and (stream.encoding or "").lower() not in ("utf-8", "utf8"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="tools/review.py", description="Check the example's concept map.")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("plan", help="draw the links to check")
    p.add_argument("out")
    p.add_argument("--size", type=int, default=40)
    p.add_argument("--seed", type=int, default=extract.REVIEW_SEEDS[-1])
    p.add_argument("--dropped-from", help="an earlier map's links, as JSON")
    p.add_argument("--dropped-label", default="an earlier map", help="which map --dropped-from holds")
    p.add_argument("--dropped-size", type=int, default=40)
    p.add_argument("--dropped-seed", type=int, default=20261208)
    p.add_argument("--order-seed", type=int, default=20261209)
    p.add_argument("--packet-size", type=int, default=40)
    p.set_defaults(func=cmd_plan)

    p = commands.add_parser("packets", help="write the packets for a plan")
    p.add_argument("plan")
    p.add_argument("folder")
    p.set_defaults(func=cmd_packets)

    p = commands.add_parser("tally", help="count the answers to a plan's packets")
    p.add_argument("plan")
    p.add_argument("--out", required=True)
    p.add_argument("--answers", nargs=3, required=True, metavar="LABEL=FILE[,FILE...]")
    p.add_argument("--reviewers", required=True, help='JSON: {"a": "<model>", "b": ..., "c": ...}')
    p.add_argument("--independence", required=True)
    p.add_argument("--map", required=True, help="which map the sample was drawn from")
    p.add_argument("--prompt", help="the reviewers' prompt, kept in the record")
    p.set_defaults(func=cmd_tally)

    p = commands.add_parser("recall-packet", help="draw concepts and write the recall packet")
    p.add_argument("out")
    p.add_argument("--size", type=int, default=20)
    p.add_argument("--seed", type=int, default=20261210)
    p.set_defaults(func=cmd_recall_packet)

    p = commands.add_parser("recall-tally", help="count the answers to the recall packet")
    p.add_argument("--size", type=int, default=20)
    p.add_argument("--seed", type=int, default=20261210)
    p.add_argument("--out", required=True)
    p.add_argument("--answers", nargs=3, required=True, metavar="LABEL=FILE")
    p.add_argument("--reviewers", required=True)
    p.add_argument("--independence", required=True)
    p.add_argument("--compare", help="an earlier map's links, as JSON, to score the same way")
    p.add_argument("--compare-label", default="an earlier map")
    p.add_argument("--prompt", help="the reviewers' prompt, kept in the record")
    p.set_defaults(func=cmd_recall_tally)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
