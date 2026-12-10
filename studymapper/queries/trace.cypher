// The trace back from one wrong answer, in one read query, with no model.
// Start at the concept the question tests. Read the student's answers up to $asOf, once. Follow
// prerequisite links in use back, up to four links, skipping any link named in $excluded as 'from>to'.
// Where two chains to a concept are equally short, keep the first by the concepts' ids, so the answer
// never depends on the order the store was written in.
// For each concept reached, count from those answers:
//   passes, fails  right and wrong answers to its questions
//   hits           wrong choices, on questions that test another concept, that show a misunderstanding about it
//   since          right answers to its questions later than the last of those fails and hits; all of them
//                  when there are no fails or hits
//   score          fails + hits - passes
//   downstream     wrong minus right answers on the concepts that need it, directly or through one other
// Its verdict is the first of these that holds:
//   untested  no answers about it at all
//   cleared   since is $clear or more
//   suspect   score is $need or more
//   unclear   anything else
// Rows come suspects first, then unclear, untested and cleared, each by score plus half of downstream,
// then the farther back, then the id. The likely gap is the first suspect; with no suspect, the answers
// do not point to any one of these concepts.
MATCH (s:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(:Attempt {id: $attempt})
      -[:ANSWERS]->(:Question)-[:TESTS]->(start:Concept)
// Read the student's answers once: what each one tests and, for a wrong choice, what it is about.
WITH start, COLLECT {
  MATCH (s)-[:HAD]->(:Session)-[:INCLUDES]->(x:Attempt)-[:ANSWERS]->(:Question)-[:TESTS]->(t:Concept)
  WHERE x.atMs <= $asOf
  OPTIONAL MATCH (x)-[:CHOSE]->(:Option)-[:SHOWS]->(:Misconception)-[:ABOUT]->(m:Concept)
  RETURN {atMs: x.atMs, correct: x.correct, tests: t.id, about: m.id} } AS answers
// Walk back: one shortest chain to each concept in reach. (A COLLECT subquery, not CALL: Relate's MCP read
// tool refuses a statement that holds a CALL subquery.)
UNWIND COLLECT {
  MATCH path = ALL SHORTEST (start)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)
        WHERE NOT (a.id + '>' + b.id) IN $excluded){0,4}(candidate:Concept)
  WITH candidate, path ORDER BY reduce(key = '', n IN nodes(path) | key + n.id + '>')
  WITH candidate, collect(path)[0] AS path
  RETURN path } AS path
WITH answers, path, last(nodes(path)) AS candidate
// Look forward from each: the concepts that need it, directly or through one other.
WITH answers, candidate, path, COLLECT {
  MATCH (candidate)((u:Concept)<-[:REQUIRES {status: 'active'}]-(d:Concept)
        WHERE NOT (d.id + '>' + u.id) IN $excluded){1,2}(later:Concept)
  RETURN DISTINCT later.id } AS needing
WITH candidate, path,
  [x IN answers WHERE x.tests = candidate.id AND x.correct] AS passed,
  [x IN answers WHERE x.tests = candidate.id AND NOT x.correct] AS failed,
  [x IN answers WHERE x.about = candidate.id AND x.tests <> candidate.id] AS misled,
  reduce(n = 0, x IN answers | CASE WHEN NOT x.tests IN needing THEN n
                                    WHEN x.correct THEN n - 1 ELSE n + 1 END) AS downstream
WITH candidate, path, passed, downstream,
  size(passed) AS passes, size(failed) AS fails, size(misled) AS hits,
  reduce(last = null, x IN failed + misled |
    CASE WHEN last IS NULL OR x.atMs > last THEN x.atMs ELSE last END) AS lastAgainst
WITH candidate, path, passes, fails, hits, downstream, fails + hits - passes AS score,
  size([x IN passed WHERE lastAgainst IS NULL OR x.atMs > lastAgainst]) AS since
WITH candidate, path, passes, fails, hits, since, score, downstream,
  CASE WHEN passes + fails + hits = 0 THEN 'untested'
       WHEN since >= $clear THEN 'cleared'
       WHEN score >= $need THEN 'suspect'
       ELSE 'unclear' END AS verdict
RETURN candidate.id AS id, candidate.name AS name, length(path) AS hops,
  [n IN nodes(path) | n.id] AS chain,
  [x IN relationships(path) | {from: startNode(x).id, to: endNode(x).id, kind: x.kind, origin: x.origin,
                               quote: x.quote, passageId: x.passageId}] AS links,
  passes, fails, hits, since, score, downstream, verdict
ORDER BY CASE verdict WHEN 'suspect' THEN 0 WHEN 'unclear' THEN 1 WHEN 'untested' THEN 2 ELSE 3 END,
  score + 0.5 * downstream DESC, hops DESC, id
