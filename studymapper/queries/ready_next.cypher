// Concepts a student is ready to learn next, as of $asOf: not yet shown, while every prerequisite in use is.
// A concept counts as shown when its last two answers, up to $asOf, were right.
MATCH (s:Student {id: $student})
MATCH (c:Concept)
OPTIONAL MATCH (s)-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(:Question)-[:TESTS]->(c)
  WHERE a.atMs <= $asOf
WITH c, a ORDER BY a.atMs DESC
WITH c, collect(a.correct)[0..2] AS lastTwo
WITH collect(CASE WHEN size(lastTwo) = 2 AND all(x IN lastTwo WHERE x) THEN c.id END) AS shown
MATCH (c:Concept)
WHERE NOT c.id IN shown
  AND all(p IN [(c)-[:REQUIRES {status: 'active'}]->(b:Concept) | b.id] WHERE p IN shown)
RETURN c.id AS concept, c.name AS name,
  COLLECT { MATCH (c)-[:REQUIRES {status: 'active'}]->(b:Concept) RETURN b.name ORDER BY b.position } AS builtOn
ORDER BY c.position
