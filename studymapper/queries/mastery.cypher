// What a student has shown about each concept up to $asOf, worked out from their answers when read: nothing
// about the student is stored but the answers themselves. score moves 40% of the way to each new answer
// (1 right, 0 wrong); streak counts the right answers since the last wrong one; tier says how much evidence.
// The answers are read once, walking out from this one student, so other students in the store cost nothing.
MATCH (s:Student {id: $student})
// One row for each answer, and one empty row for each concept, so that a concept with no answers still appears.
UNWIND COLLECT {
         MATCH (s)-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(:Question)-[:TESTS]->(c:Concept)
         WHERE a.atMs <= $asOf
         RETURN [c, a.atMs, CASE WHEN a.correct THEN 1.0 ELSE 0.0 END] }
     + COLLECT { MATCH (c:Concept) RETURN [c, null, null] } AS row
WITH row[0] AS c, row[1] AS atMs, row[2] AS x ORDER BY atMs
WITH c, collect(x) AS answers
RETURN c.id AS concept, size(answers) AS answered,
  round(reduce(score = 0.0, x IN answers | 0.6 * score + 0.4 * x), 3) AS score,
  reduce(run = 0, x IN answers | CASE WHEN x = 1.0 THEN run + 1 ELSE 0 END) AS streak,
  CASE WHEN size(answers) = 0 THEN 'none' WHEN size(answers) < 3 THEN 'tentative'
       WHEN size(answers) < 6 THEN 'provisional' ELSE 'established' END AS tier
ORDER BY c.position
