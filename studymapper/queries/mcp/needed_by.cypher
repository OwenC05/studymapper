// The concepts that need this one by a prerequisite link in use, each link with how it was checked
// (origin: reviewed or extracted) and the book's words for it.
MATCH (a:Concept)-[r:REQUIRES {status: 'active'}]->(:Concept {id: $concept})
RETURN a.id AS id, a.name AS name, r.kind AS kind, r.origin AS origin, r.quote AS quote, r.passageId AS passageId
ORDER BY a.position, a.id
