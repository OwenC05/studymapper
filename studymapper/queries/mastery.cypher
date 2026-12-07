// What a student has shown about each concept up to $asOf, worked out from their answers when read: nothing
// about the student is stored but the answers themselves. score moves 40% of the way to each new answer
// (1 right, 0 wrong); streak counts the right answers since the last wrong one; tier says how much evidence.
MATCH (s:Student {id: $student})
MATCH (c:Concept)
OPTIONAL MATCH (s)-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(:Question)-[:TESTS]->(c)
  WHERE a.atMs <= $asOf
WITH c, a ORDER BY a.atMs
WITH c, collect(CASE WHEN a IS NULL THEN null WHEN a.correct THEN 1.0 ELSE 0.0 END) AS answers
RETURN c.id AS concept, size(answers) AS answered,
  round(reduce(score = 0.0, x IN answers | 0.6 * score + 0.4 * x), 3) AS score,
  reduce(run = 0, x IN answers | CASE WHEN x = 1.0 THEN run + 1 ELSE 0 END) AS streak,
  CASE WHEN size(answers) = 0 THEN 'none' WHEN size(answers) < 3 THEN 'tentative'
       WHEN size(answers) < 6 THEN 'provisional' ELSE 'established' END AS tier
ORDER BY c.position
