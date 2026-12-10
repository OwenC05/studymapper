// The key points an explanation covers, by position (web/static/study.js, WRITE_COVERS).
MATCH (e:Explanation {id: $id})-[:EXPLAINS]->(c:Concept)
MATCH (c)-[:HAS_POINT]->(p:Point) WHERE p.position IN $covered
CREATE (e)-[:COVERS]->(p)
