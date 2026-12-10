// The likely gap's evidence, for progress and gap: this student's answers on each concept within four links of
// the target (as find_gap_reach.cypher counts reach) that holds a wrong one, with how many were wrong and
// whether the latest was right.
MATCH (target:Concept {id: $target})
MATCH path = ALL SHORTEST (target)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)){0,4}(c:Concept)
WITH collect(DISTINCT c.id) AS reachIds
MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(x:Attempt)-[:ANSWERS]->(:Question)
      -[:TESTS]->(t:Concept)
WHERE t.id IN reachIds
WITH t, x ORDER BY x.atMs DESC
WITH t, collect(x.correct) AS answers
WHERE any(v IN answers WHERE v = false)
RETURN t.id AS concept, t.name AS name, size([v IN answers WHERE v = false]) AS wrong, answers[0] AS latest
ORDER BY t.position
