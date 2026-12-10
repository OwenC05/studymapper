// This student's latest explanation of each concept they explained, with the concept's key points and the
// positions of those it covered.
MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:WROTE]->(e:Explanation)-[:EXPLAINS]->(c:Concept)
WITH c, e ORDER BY e.atMs DESC
WITH c, collect(e)[0] AS e
RETURN c.id AS concept, c.name AS name, e.atMs AS atMs,
  COLLECT { MATCH (c)-[:HAS_POINT]->(p:Point) RETURN p.text ORDER BY p.position } AS points,
  COLLECT { MATCH (c)-[:HAS_POINT]->(p:Point) RETURN p.position ORDER BY p.position } AS positions,
  COLLECT { MATCH (e)-[:COVERS]->(p:Point) RETURN p.position } AS covered
ORDER BY atMs DESC
