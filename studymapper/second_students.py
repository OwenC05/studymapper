# A second model of invented students, for the benchmark. Written on 10 December 2026 by a different AI coding
# tool (Codex), from a brief that held only the course data and the task; it was told to read nothing else.
# Everything below this header is the file as it was handed over, unchanged. Do not tune it:
# studymapper/benchmark.py runs it to see what the trace does on students the first script did not make.
"""Simulate a cohort studying for a multiple-choice course.

A gap is a persistent weakness in an idea. A learner can recognise an answer
to a familiar item while still struggling to use the idea elsewhere. On a new
item, solving requires retrieving the focal concept and sometimes a supporting
prerequisite. An explicit use carries more weight than an assumed background
idea. Influence fades along a chain. When routes overlap, the strongest route
carries the influence, so the same missing idea is counted once per item.

The distinction between knowing and answering draws on slip and guess
parameters in Corbett and Anderson's knowledge tracing. The prerequisite
mechanism draws on cognitive diagnosis models with conjunctive skill
requirements, softened here because different items depend on a skill to
different degrees. Unresolved questions attract distractors associated with
weak ideas. Retrieval practice (Roediger and Karpicke) and the spacing model
of Pavlik and Anderson motivate gains from practice that depend on timing.
I use separate fading traces for concept practice and exact-answer memory.

This is a stratified sample of study episodes ending in a difficulty. Primary
gaps are shuffled across the eligible concepts for coverage. A learner studies
a unit that draws on their primary gap. Earlier sessions mix syllabus progress,
related material and reviews prompted by actual errors. The last response
is sampled conditional on an error in the unit, using the same response model
as every other trial. Its distractor need not identify the primary gap.

All numerical parameters for people, item difficulty, prerequisite strengths,
guesses, slips, learning, retention, timing and study choices are my own
judgement. They are uncalibrated. Cohort size and record bounds come from
the interface. The gap labels describe conceptual knowledge over these few
sessions and can coexist with brief gains after feedback.

Task files read: INTERFACE.md, inputs/concepts.json, inputs/links.json,
inputs/questions.json, inputs/example-record.json, and check.py. Before the
brief, the Orca dispatch instructions in ~/.agents/skills/orchestration/SKILL.md
were read to obtain the assignment. No outside model or student data was used.
"""

import heapq
import math
import random


def students(concepts, links, questions, seed):
    """Return 100 reproducible study histories for the supplied course."""
    rng = random.Random(seed)
    hour = 3_600_000
    day = 24 * hour
    syllabus = [c["id"] for c in sorted(concepts, key=lambda c: (c["order"], c["id"]))]
    rank = {c: i for i, c in enumerate(syllabus)}
    by_topic = {c: [] for c in syllabus}
    for q in sorted(questions, key=lambda q: q["id"]):
        by_topic[q["concept"]].append(q)
    tested = [c for c in syllabus if by_topic[c]]
    position = {c: i for i, c in enumerate(tested)}

    def pick(items, weights):
        return rng.choices(items, weights=weights, k=1)[0]

    edges = {c: {} for c in syllabus}
    for link in links:
        target, prior = link["from"], link["to"]
        strength = 0.75 if link["kind"] == "uses" else 0.55
        edges[target][prior] = max(edges[target].get(prior, 0.0), strength)

    # Strongest path product. A cycle cannot increase a path's strength.
    influence = {}
    for target in syllabus:
        best = {target: 1.0}
        queue = [(-1.0, target)]
        while queue:
            negative, current = heapq.heappop(queue)
            strength = -negative
            if strength < best[current]:
                continue
            for prior, edge in edges[current].items():
                candidate = strength * edge
                if candidate > best.get(prior, 0.0):
                    best[prior] = candidate
                    heapq.heappush(queue, (-candidate, prior))
        del best[target]
        influence[target] = best

    # A tagged prerequisite provides item-specific evidence of which part of
    # the target skill this question calls upon. Other requirements are softer.
    item_demands, item_ease, attractions = {}, {}, {}
    for target in tested:
        for q in by_topic[target]:
            qid = q["id"]
            demand = {g: 0.78 * w for g, w in influence[target].items()}
            item_ease[qid] = rng.lognormvariate(0, 0.36)
            for option in q["options"]:
                if option["correct"]:
                    continue
                attractions[option["id"]] = rng.lognormvariate(0, 0.33)
                tag = option["about"]
                if tag in influence[target]:
                    demand[tag] = max(demand[tag], 0.89)
                    for prior, weight in influence[tag].items():
                        if prior != target:
                            demand[prior] = max(demand.get(prior, 0.0), 0.89 * weight)
            item_demands[qid] = demand

    dependents = {g: [c for c in tested if g in influence[c]] for g in syllabus}
    eligible = [g for g in syllabus if dependents[g]]
    deck = eligible.copy()
    nearby = {c: [t for t in tested if abs(rank[t] - rank[c]) <= 9] for c in tested}
    prior_topics = {c: [t for t in tested if t in influence[c]] for c in tested}

    def study_topic(focus):
        roll = rng.random()
        if roll < 0.30:
            return focus
        if roll < 0.62 and prior_topics[focus]:
            pool = prior_topics[focus]
            return pick(pool, [influence[focus][t] ** 2 for t in pool])
        if roll < 0.92:
            pool = nearby[focus]
            return pick(pool, [math.exp(-abs(rank[t] - rank[focus]) / 3.5) for t in pool])
        return tested[rng.randrange(position[focus] + 1)]

    def trace_at(trace, key, now, half_life):
        if key not in trace:
            return 0.0
        previous, level = trace[key]
        return level * 2.0 ** (-(now - previous) / half_life)

    def reinforce(trace, key, now, half_life, gain):
        existing = trace_at(trace, key, now, half_life)
        trace[key] = (now, existing + (1.0 - existing) * gain)

    cohort = []
    for number in range(100):
        index = number % len(deck)
        if index == 0:
            rng.shuffle(deck)
        primary = deck[index]
        pool = dependents[primary]
        unit = pick(pool, [influence[c][primary] ** 1.8 for c in pool])
        gaps = [primary]
        other = [g for g in eligible if g != primary and g != unit]
        if other and rng.random() < 0.38:
            related = [g for g in other if g in influence[unit]]
            if related and rng.random() < 0.64:
                gaps.append(pick(related, [influence[unit][g] for g in related]))
            else:
                weights = [0.14 + math.exp(-abs(rank[g] - rank[primary]) / 12) for g in other]
                gaps.append(pick(other, weights))

        ability = 0.69 + 0.24 * rng.betavariate(4, 2)
        baseline = {c: min(0.98, max(0.52, rng.gauss(ability, 0.072))) for c in syllabus}
        for g in gaps:
            baseline[g] = 0.04 + 0.19 * rng.betavariate(2, 2)
        guess = rng.uniform(0.18, 0.31)
        slip = rng.uniform(0.018, 0.085)
        reviews_feedback = rng.uniform(0.44, 0.92)
        schedules_review = rng.uniform(0.25, 0.66)
        concept_life = rng.uniform(2.0, 6.0) * day
        item_life = rng.uniform(0.4, 2.0) * day
        pace_seconds = rng.lognormvariate(math.log(38), 0.31)
        practice, recall, previous_wrong, last_seen = {}, {}, {}, {}
        reviews = []

        def own_access(topic, now):
            capacity = 0.20 if topic in gaps else 0.72
            base = baseline[topic]
            return base + (1 - base) * capacity * trace_at(practice, topic, now, concept_life)

        def supported_access(topic, demands, now):
            chance = own_access(topic, now)
            for g in gaps:
                chance *= 1 - demands.get(g, 0.0) * (1 - own_access(g, now))
            return chance

        def response_weights(q, now, readiness, lapse):
            qid, topic = q["id"], q["concept"]
            access = supported_access(topic, item_demands[qid], now)
            odds_factor = readiness * item_ease[qid]
            solve = access * odds_factor / (1 - access + access * odds_factor)
            solve += (1 - solve) * trace_at(recall, qid, now, item_life)
            correct = solve * (1 - lapse) + (1 - solve) * guess
            attraction = []
            old_choice, old_time = previous_wrong.get(qid, (None, now))
            for option in q["options"]:
                if option["correct"]:
                    attraction.append(0.0)
                    continue
                tag = option["about"]
                weakness = 1 - supported_access(tag, influence[tag], now) if tag in baseline else 0.5
                weight = attractions[option["id"]] * (0.16 + 2.4 * weakness ** 2)
                if old_choice == option["id"]:
                    weight *= 1 + 1.5 * 2.0 ** (-(now - old_time) / item_life)
                attraction.append(weight)
            total = sum(attraction)
            slip_per_option = solve * lapse / (len(attraction) - 1)
            unresolved_error = (1 - solve) * (1 - guess)
            return [correct if o["correct"] else slip_per_option + unresolved_error * w / total
                    for o, w in zip(q["options"], attraction)]

        def item_weight(q, now):
            seen = last_seen.get(q["id"])
            if seen is None:
                return 1.0
            return 1 - 0.88 * 2.0 ** (-(now - seen) / day)

        n_sessions = pick(range(3, 11), [8, 16, 22, 21, 16, 10, 5, 2])
        typical_length = rng.uniform(10, 23)
        lengths = [min(30, max(5, round(rng.gauss(typical_length, 4)))) for _ in range(n_sessions)]
        for _ in range(max(0, 40 - sum(lengths))):
            lengths[rng.randrange(n_sessions)] += 1
        start_lead = rng.randint(6, 25)
        now = 1_790_000_000_000 + rng.randrange(28 * day)
        sessions = []
        attempts = 0
        for s, length in enumerate(lengths):
            if s:
                days_off = pick([0.23, 1, 2, 3, 5], [8, 45, 24, 15, 8])
                now += round(days_off * day * rng.uniform(0.82, 1.16))
            focus = unit
            if s < n_sessions - 1:
                if prior_topics[unit] and rng.random() < 0.32:
                    pool = prior_topics[unit]
                    focus = pick(pool, [influence[unit][t] ** 2 for t in pool])
                else:
                    lead = start_lead * (1 - s / (n_sessions - 1))
                    centre = round(position[unit] - lead + rng.gauss(0, 3))
                    focus = tested[min(len(tested) - 1, max(0, centre))]
            readiness = rng.lognormvariate(0, 0.22)
            session = {"startMs": now, "answers": []}
            for j in range(length):
                lapse = slip * (1 + 0.36 * j / length)
                final = s == n_sessions - 1 and j == length - 1
                if final:
                    # Jointly condition the usual within-topic item and option
                    # probabilities on an error, including the item's difficulty.
                    candidates, masses = [], []
                    for q in by_topic[unit]:
                        weights = response_weights(q, now, readiness, lapse)
                        exposure = item_weight(q, now)
                        for option, weight in zip(q["options"], weights):
                            if not option["correct"]:
                                candidates.append((q, option))
                                masses.append(exposure * weight)
                    q, option = pick(candidates, masses)
                else:
                    if reviews and reviews[0][0] <= attempts and rng.random() < 0.78:
                        _, topic = heapq.heappop(reviews)
                    else:
                        topic = study_topic(focus)
                    pool = by_topic[topic]
                    q = pick(pool, [item_weight(item, now) for item in pool])
                    option = pick(q["options"], response_weights(q, now, readiness, lapse))

                qid, topic = q["id"], q["concept"]
                familiar = trace_at(recall, qid, now, item_life)
                seconds = pace_seconds * (1 - 0.32 * familiar) * rng.lognormvariate(0, 0.46)
                now += round(1000 * max(3, min(240, seconds)))
                right = option["correct"]
                session["answers"].append({"question": qid, "option": option["id"],
                                           "correct": right, "atMs": now})
                attempts += 1
                last_seen[qid] = now
                if right or rng.random() < reviews_feedback:
                    # Near-immediate repetitions contribute less transferable
                    # practice than retrieval after an interval.
                    last_practice = practice.get(topic, (now - day, 0))[0]
                    spacing = 0.55 + 0.45 * min(1.0, (now - last_practice) / day)
                    gain = 0.32 if right else 0.18
                    reinforce(practice, topic, now, concept_life, gain * spacing)
                    reinforce(recall, qid, now, item_life, 0.53 if right else 0.45)
                    previous_wrong.pop(qid, None)
                else:
                    previous_wrong[qid] = (option["id"], now)
                if not right and rng.random() < schedules_review:
                    heapq.heappush(reviews, (attempts + rng.randint(2, 9), topic))
            sessions.append(session)
        cohort.append({"id": "x%03d" % (number + 1), "gaps": gaps, "sessions": sessions})
    return cohort
