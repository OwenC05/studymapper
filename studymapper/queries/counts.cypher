// What the store holds. `demo` prints this first.
RETURN
  COUNT { MATCH (:Course) } AS courses,
  COUNT { MATCH (:Module) } AS modules,
  COUNT { MATCH (:Passage) } AS passages,
  COUNT { MATCH (:Concept) } AS concepts,
  COUNT { MATCH (:Concept)-[:REQUIRES {status: 'active'}]->(:Concept) } AS activeLinks,
  COUNT { MATCH (:Concept)-[:REQUIRES {status: 'rejected'}]->(:Concept) } AS rejectedLinks,
  COUNT { MATCH (:Concept)-[r]->(:Concept) WHERE type(r) <> 'REQUIRES' } AS relations,
  COUNT { MATCH (:Passage)-[:MENTIONS]->(:Concept) } AS mentions,
  COUNT { MATCH (:Question) } AS questions,
  COUNT { MATCH (:Student) } AS students,
  COUNT { MATCH (:Attempt) } AS attempts
