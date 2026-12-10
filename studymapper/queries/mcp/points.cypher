// A concept's key points, in order: what an explanation of it is marked against.
MATCH (:Concept {id: $concept})-[:HAS_POINT]->(p:Point)
RETURN p.position AS position, p.text AS text
ORDER BY p.position
