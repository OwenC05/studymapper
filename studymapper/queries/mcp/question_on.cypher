// A question on one concept for this student: one they have never answered, else the one they answered
// longest ago. Questions in $skip (answered in this chat already) are left out.
MATCH (q:Question)-[:TESTS]->(:Concept {id: $concept})
WHERE NOT q.id IN $skip
WITH q, COLLECT { MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q)
                  RETURN a.atMs } AS times
WITH q, reduce(last = -1, t IN times | CASE WHEN t > last THEN t ELSE last END) AS last
RETURN q.id AS question, last
ORDER BY last, q.position, q.id
LIMIT 1
