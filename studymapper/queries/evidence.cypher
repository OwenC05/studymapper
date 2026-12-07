// What a student's record says about one concept, up to $asOf: every answer to a question on it, and every
// wrong choice on another question that shows a misunderstanding about it. The trace counts the same things.
MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q:Question)
      -[:TESTS]->(tested:Concept)
WHERE a.atMs <= $asOf
MATCH (a)-[:CHOSE]->(chosen:Option)
OPTIONAL MATCH (chosen)-[:SHOWS]->(m:Misconception)-[:ABOUT]->(about:Concept)
WITH a, q, tested, chosen, m, about
WHERE tested.id = $concept OR about.id = $concept
RETURN a.id AS attempt, a.atMs AS atMs, a.correct AS correct, q.id AS question, q.stem AS stem,
  tested.id AS tests, tested.name AS testsName, chosen.text AS chose, m.text AS misconception,
  CASE WHEN tested.id = $concept THEN 'answer' ELSE 'elsewhere' END AS kind
ORDER BY atMs
