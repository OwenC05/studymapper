// One passage of the course text, where it comes from, and every quote the map takes from it: the concepts
// it introduces and the prerequisite links it shows, each resting on the passage's exact words.
MATCH (m:Module)-[:HAS_PASSAGE]->(p:Passage {id: $passage})
RETURN p.id AS id, p.heading AS heading, p.text AS text, p.locator AS locator,
  m.title AS module, m.book AS book, m.licence AS licence,
  COLLECT { MATCH (p)-[i:INTRODUCES]->(c:Concept)
            RETURN {quote: i.quote, concept: c.name} ORDER BY c.position } AS introduces,
  COLLECT { MATCH (a:Concept)-[r:REQUIRES]->(b:Concept) WHERE r.passageId = p.id
            RETURN {quote: r.quote, from: a.name, to: b.name, kind: r.kind, status: r.status}
            ORDER BY a.position, b.position } AS links
