// Everything the store holds about one concept: where it is introduced, in the passage's own words; what it
// requires and what requires it, each link with its quote; its other relations; its questions and key points.
MATCH (m:Module)-[:HAS_PASSAGE]->(p:Passage)-[i:INTRODUCES]->(c:Concept {id: $concept})
RETURN c.id AS id, c.name AS name, c.summary AS summary, c.position AS position,
  m.title AS module, m.book AS book, p.id AS passageId, p.heading AS heading, i.quote AS quote,
  COLLECT { MATCH (c)-[r:REQUIRES]->(b:Concept)
            RETURN {id: b.id, name: b.name, kind: r.kind, status: r.status, origin: r.origin,
                    quote: r.quote, passageId: r.passageId} ORDER BY b.position } AS requires,
  COLLECT { MATCH (a:Concept)-[r:REQUIRES]->(c)
            RETURN {id: a.id, name: a.name, kind: r.kind, status: r.status} ORDER BY a.position } AS requiredBy,
  COLLECT { MATCH (c)-[r]->(b:Concept) WHERE type(r) <> 'REQUIRES'
            RETURN {type: type(r), id: b.id, name: b.name, quote: r.quote, passageId: r.passageId}
            ORDER BY b.position, type(r) } AS relatesTo,
  COLLECT { MATCH (a:Concept)-[r]->(c) WHERE type(r) <> 'REQUIRES'
            RETURN {type: type(r), id: a.id, name: a.name, quote: r.quote, passageId: r.passageId}
            ORDER BY a.position, type(r) } AS relatedFrom,
  COLLECT { MATCH (q:Question)-[:TESTS]->(c) RETURN {id: q.id, stem: q.stem} ORDER BY q.position } AS questions,
  COLLECT { MATCH (c)-[h:HAS_POINT]->(pt:Point)
            RETURN {position: pt.position, text: pt.text, quote: h.quote} ORDER BY pt.position } AS points
