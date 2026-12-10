// Concepts a student is ready to learn next, as of $asOf: this one's last two answers were not both right,
// while for every prerequisite in use they were. This is not the map's score.
// The answers are read once, walking out from this one student, so other students in the store cost nothing.
OPTIONAL MATCH (s:Student {id: $student})
WITH COLLECT {
  MATCH (s)-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(:Question)-[:TESTS]->(t:Concept)
  WHERE a.atMs <= $asOf
  WITH t, a ORDER BY a.atMs DESC
  WITH t, collect(a.correct)[0..2] AS lastTwo
  WHERE size(lastTwo) = 2 AND all(x IN lastTwo WHERE x)
  RETURN t.id } AS shown
MATCH (c:Concept)
WHERE NOT c.id IN shown
  AND all(p IN [(c)-[:REQUIRES {status: 'active'}]->(b:Concept) | b.id] WHERE p IN shown)
RETURN c.id AS concept, c.name AS name,
  COLLECT { MATCH (c)-[:REQUIRES {status: 'active'}]->(b:Concept) RETURN b.name ORDER BY b.position } AS builtOn
ORDER BY c.position
