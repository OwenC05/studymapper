// What a student has shown about each concept up to $asOf, worked out from their answers when read: nothing
// about the student is stored but the answers themselves. score moves 40% of the way to each new answer
// (1 right, 0 wrong); streak counts the right answers since the last wrong one; tier says how much evidence.
// The answers are read once, walking out from this one student, so other students in the store cost nothing.
MATCH (s:Student {id: $student})
WITH COLLECT {
  MATCH (s)-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(:Question)-[:TESTS]->(t:Concept)
  WHERE a.atMs <= $asOf
  WITH t, a ORDER BY a.atMs
  WITH t, collect(CASE WHEN a.correct THEN 1.0 ELSE 0.0 END) AS answers
  RETURN {id: t.id, answers: answers} } AS seen
MATCH (c:Concept)
WITH c, coalesce([x IN seen WHERE x.id = c.id | x.answers][0], []) AS answers
RETURN c.id AS concept, size(answers) AS answered,
  round(reduce(score = 0.0, x IN answers | 0.6 * score + 0.4 * x), 3) AS score,
  reduce(run = 0, x IN answers | CASE WHEN x = 1.0 THEN run + 1 ELSE 0 END) AS streak,
  CASE WHEN size(answers) = 0 THEN 'none' WHEN size(answers) < 3 THEN 'tentative'
       WHEN size(answers) < 6 THEN 'provisional' ELSE 'established' END AS tier
ORDER BY c.position
