// For citing the book: each passage named by id, and each passage that introduces a concept named, with
// its book and heading.
MATCH (m:Module)-[:HAS_PASSAGE]->(p:Passage)
WHERE p.id IN $passages OR EXISTS { (p)-[:INTRODUCES]->(c:Concept) WHERE c.id IN $concepts }
RETURN p.id AS id, m.book AS book, p.heading AS heading,
  COLLECT { MATCH (p)-[:INTRODUCES]->(c:Concept) WHERE c.id IN $concepts RETURN c.id } AS introduces
ORDER BY p.id
