// The whole map in one row: every concept with the module that introduces it, in course order, and every
// prerequisite link with its kind and whether it is in use.
MATCH (m:Module)-[:HAS_PASSAGE]->(:Passage)-[:INTRODUCES]->(c:Concept)
WITH c, m ORDER BY c.position
WITH collect({id: c.id, name: c.name, position: c.position, module: m.id, moduleTitle: m.title,
              modulePosition: m.position, book: m.book}) AS concepts
// The links are read in a subquery, so that nothing is grouped by the list of concepts.
WITH concepts,
  COLLECT { MATCH (later:Concept)-[r:REQUIRES]->(earlier:Concept)
            RETURN {from: later.id, to: earlier.id, kind: r.kind, status: r.status, origin: r.origin}
            ORDER BY later.position, earlier.position } AS links
// A store with no prerequisite link has no map: it gives no row.
WHERE size(links) > 0
RETURN concepts, links
