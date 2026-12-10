// Find your own gap: what this student's answers say so far, in one read query, with no model.
// reach   the target and every concept it needs within four prerequisite links in use
// below   for a concept: itself and every concept in reach that it needs, staying in reach
// Read this student's answers on the reach; the latest answer on a concept wins.
//   right   shows that concept and everything below it
//   wrong   marks that concept failed
// lowest  failed concepts with no failed concept below them
// open    concepts in reach neither shown nor failed and, once anything has failed, below a lowest
//         failed concept. These are the places the gap can still be.
// One row per lowest failed concept: usually one row, the likely gap. Each row carries one shortest
// chain from the target back to it, first by the concepts' ids where two are equally short, with the
// book's words for every link. Rows come farthest back first, then by id. No rows: no wrong answer yet.
MATCH (s:Student {id: $student}), (target:Concept {id: $target})
// Reach: one shortest chain from the target to each concept it needs.
MATCH path = ALL SHORTEST (target)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)){0,4}(c:Concept)
WITH s, c, path ORDER BY reduce(key = '', n IN nodes(path) | key + n.id + '>')
WITH s, c, collect(path)[0] AS path
WITH s, collect({concept: c, path: path}) AS found
WITH s, found, [f IN found | f.concept.id] AS reachIds
// Below: from each concept in reach, walk on down without leaving the reach.
UNWIND found AS f
WITH s, reachIds, f.concept AS c, f.path AS path
MATCH ANY SHORTEST (c)((u:Concept)-[:REQUIRES {status: 'active'}]->(d:Concept) WHERE d.id IN reachIds){0,}(x:Concept)
WITH s, c, path, collect(DISTINCT x.id) AS below
WITH s, collect({id: c.id, name: c.name, path: path, below: below}) AS reach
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
  [t IN failed WHERE none(g IN failed WHERE g.id <> t.id AND g.id IN t.below)] AS lowest
WITH reach, answers, shown, failedIds, [t IN lowest | t.id] AS lowestIds,
  reduce(ids = [], t IN lowest | ids + t.below) AS underLowest
WITH reach, answers, lowestIds,
  [r IN reach WHERE NOT r.id IN shown AND NOT r.id IN failedIds
                    AND (size(failedIds) = 0 OR r.id IN underLowest) | r.id] AS openIds
UNWIND reach AS r
WITH r, reach, answers, openIds
WHERE r.id IN lowestIds
RETURN r.id AS id, r.name AS name, [n IN nodes(r.path) | n.id] AS chain,
  [x IN relationships(r.path) | {from: startNode(x).id, to: endNode(x).id, kind: x.kind, origin: x.origin,
                                 quote: x.quote, passageId: x.passageId}] AS links,
  size(answers) AS asked, size(reach) AS reach, size(openIds) AS open
ORDER BY size(chain) DESC, id
