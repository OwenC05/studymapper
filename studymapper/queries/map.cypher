// The whole map in one row: every concept with the module that introduces it, in course order, and every
// prerequisite link with its kind and whether it is in use.
RETURN
  COLLECT { MATCH (m:Module)-[:HAS_PASSAGE]->(:Passage)-[:INTRODUCES]->(c:Concept)
            RETURN {id: c.id, name: c.name, position: c.position, module: m.id, moduleTitle: m.title,
                    modulePosition: m.position, book: m.book} ORDER BY c.position } AS concepts,
  COLLECT { MATCH (later:Concept)-[r:REQUIRES]->(earlier:Concept)
            RETURN {from: later.id, to: earlier.id, kind: r.kind, status: r.status, origin: r.origin}
            ORDER BY later.position, earlier.position } AS links
