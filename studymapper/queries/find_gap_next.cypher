// Find your own gap: which concept to ask this student about next, in one read query, with no model.
// It works the way `git bisect` finds a bad commit: each question is chosen to halve what is left.
// reach   the target and every concept it needs within four prerequisite links in use
// below   for a concept: itself and every concept in reach that it needs, staying in reach
// Read this student's answers on the reach; the latest answer on a concept wins.
//   right   shows that concept and everything below it
//   wrong   marks that concept failed
// lowest  failed concepts with no failed concept below them
// open    concepts in reach neither shown nor failed and, once anything has failed, below a lowest
//         failed concept. These are the places the gap can still be.
// One row per open concept that has a question this student has not answered. The row says how many
// open concepts a right answer would rule out (below) out of how many are open (open). The most even
// split comes first, then the concept nearest the target, then the id. No rows: the search is over.
MATCH (s:Student {id: $student}), (target:Concept {id: $target})
// Reach: one shortest chain from the target to each concept it needs.
MATCH path = ALL SHORTEST (target)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)){0,4}(c:Concept)
WITH s, c, path ORDER BY reduce(key = '', n IN nodes(path) | key + n.id + '>')
WITH s, c, collect(path)[0] AS path
WITH s, collect({concept: c, hops: length(path)}) AS found
WITH s, found, [f IN found | f.concept.id] AS reachIds
// Below: from each concept in reach, walk on down without leaving the reach.
UNWIND found AS f
WITH s, reachIds, f.concept AS c, f.hops AS hops
MATCH ANY SHORTEST (c)((u:Concept)-[:REQUIRES {status: 'active'}]->(d:Concept) WHERE d.id IN reachIds){0,}(x:Concept)
WITH s, c, hops, collect(DISTINCT x.id) AS below
WITH s, collect({id: c.id, name: c.name, hops: hops, below: below}) AS reach
// Read the student's answers on the reach once, newest first.
WITH reach, COLLECT {
  MATCH (s)-[:HAD]->(:Session)-[:INCLUDES]->(x:Attempt)-[:ANSWERS]->(q:Question)-[:TESTS]->(t:Concept)
  WHERE t.id IN [r IN reach | r.id]
  RETURN {concept: t.id, question: q.id, correct: x.correct}
  ORDER BY x.atMs DESC, x.id DESC } AS answers
WITH reach, answers,
  [r IN reach | {id: r.id, below: r.below, last: [x IN answers WHERE x.concept = r.id][0]}] AS state
WITH reach, answers,
  [t IN state WHERE t.last.correct = false | t] AS failed,
  reduce(ids = [], t IN state | CASE WHEN t.last.correct = true THEN ids + t.below ELSE ids END) AS shown
WITH reach, answers, shown, [t IN failed | t.id] AS failedIds,
  reduce(ids = [], t IN failed |
    CASE WHEN none(g IN failed WHERE g.id <> t.id AND g.id IN t.below) THEN ids + t.below ELSE ids END) AS underLowest
WITH reach, answers,
  [r IN reach WHERE NOT r.id IN shown AND NOT r.id IN failedIds
                    AND (size(failedIds) = 0 OR r.id IN underLowest) | r.id] AS openIds
// Ask only where there is a question this student has not answered.
UNWIND reach AS r
WITH r, openIds, [x IN answers | x.question] AS answered
WHERE r.id IN openIds
MATCH (q:Question)-[:TESTS]->(:Concept {id: r.id})
WHERE NOT q.id IN answered
WITH r, openIds, min(q.id) AS question
RETURN r.id AS id, r.name AS name, size([b IN r.below WHERE b IN openIds]) AS below,
  size(openIds) AS open, r.hops AS hops, question
ORDER BY abs(2 * below - open), hops, id
