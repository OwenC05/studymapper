// The searches a student has made: each target kept on their answers (write_search_answer.cypher), with the first
// and last time they answered in it, and their answers on the target concept itself, newest first.
MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)
WHERE a.target IS NOT NULL
WITH a.target AS target, min(a.atMs) AS firstMs, max(a.atMs) AS lastMs
MATCH (t:Concept {id: target})
RETURN target, t.name AS name, firstMs, lastMs,
  COLLECT { MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(x:Attempt)-[:ANSWERS]->(:Question)
                  -[:TESTS]->(t)
            RETURN x.correct ORDER BY x.atMs DESC } AS onTarget
ORDER BY lastMs DESC, target
