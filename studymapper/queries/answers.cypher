// A student's answers, newest first: the question, the concept it tests, the option chosen and, for a
// wrong choice, the misunderstanding it shows and the concept that misunderstanding is about.
MATCH (:Student {id: $student})-[:HAD]->(se:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q:Question)
      -[:TESTS]->(c:Concept)
MATCH (a)-[:CHOSE]->(chosen:Option)
OPTIONAL MATCH (chosen)-[:SHOWS]->(m:Misconception)-[:ABOUT]->(about:Concept)
RETURN a.id AS attempt, a.atMs AS atMs, a.correct AS correct, se.id AS session,
  q.id AS question, q.stem AS stem, c.id AS concept, c.name AS conceptName,
  chosen.id AS option, chosen.text AS chose, m.text AS misconception, about.id AS about, about.name AS aboutName
ORDER BY atMs DESC
