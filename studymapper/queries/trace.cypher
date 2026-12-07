// The trace back from one wrong answer, in one read query, with no model.
// Start at the concept the question tests. Follow prerequisite links in use back, up to four links,
// skipping any link named in $excluded as 'from>to'. Where two chains to a concept are equally short,
// keep the first by the concepts' ids, so the answer never depends on the order the store was written in.
// For each concept reached, count the student's own record up to $asOf: right and wrong answers to its
// questions, and wrong choices on other questions that show a misunderstanding about it. Then:
//   suspect   at least $need pieces of evidence against it, and more against than for
//   cleared   nothing against it, and at least $clear right answers
//   untested  no answers about it at all
//   unclear   anything else
// The likely gap is the first suspect; with no suspect, there are not enough answers to tell.
MATCH (s:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(:Attempt {id: $attempt})
      -[:ANSWERS]->(:Question)-[:TESTS]->(start:Concept)
MATCH path = ALL SHORTEST (start)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)
      WHERE NOT a.id + '>' + b.id IN $excluded){0,4}(candidate:Concept)
WITH s, candidate, path ORDER BY reduce(key = '', n IN nodes(path) | key + n.id + '>')
WITH s, candidate, collect(path)[0] AS path
WITH s, candidate, path,
  COUNT { MATCH (candidate)<-[:TESTS]-(:Question)<-[:ANSWERS]-(x:Attempt {correct: true})
                <-[:INCLUDES]-(:Session)<-[:HAD]-(s) WHERE x.atMs <= $asOf } AS passes,
  COUNT { MATCH (candidate)<-[:TESTS]-(:Question)<-[:ANSWERS]-(x:Attempt {correct: false})
                <-[:INCLUDES]-(:Session)<-[:HAD]-(s) WHERE x.atMs <= $asOf } AS fails,
  COUNT { MATCH (candidate)<-[:ABOUT]-(:Misconception)<-[:SHOWS]-(:Option)<-[:CHOSE]-(x:Attempt)
                <-[:INCLUDES]-(:Session)<-[:HAD]-(s), (x)-[:ANSWERS]->(q:Question)
          WHERE x.atMs <= $asOf AND NOT (q)-[:TESTS]->(candidate) } AS hits
WITH candidate, path, passes, fails, hits, fails + hits - passes AS score
WITH candidate, path, passes, fails, hits, score,
  CASE WHEN passes + fails + hits = 0 THEN 'untested'
       WHEN fails + hits = 0 AND passes >= $clear THEN 'cleared'
       WHEN fails + hits >= $need AND score > 0 THEN 'suspect'
       ELSE 'unclear' END AS verdict
RETURN candidate.id AS id, candidate.name AS name, length(path) AS hops,
  [n IN nodes(path) | n.id] AS chain,
  [x IN relationships(path) | {from: startNode(x).id, to: endNode(x).id, kind: x.kind, origin: x.origin,
                               quote: x.quote, passageId: x.passageId}] AS links,
  passes, fails, hits, score, verdict
ORDER BY CASE verdict WHEN 'suspect' THEN 0 WHEN 'unclear' THEN 1 WHEN 'untested' THEN 2 ELSE 3 END,
  score DESC, hops DESC, id
