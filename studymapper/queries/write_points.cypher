// The key points a student's own explanation of a concept should contain, each with the passage's words for it.
UNWIND $points AS p
MATCH (c:Concept {id: p.concept})
CREATE (c)-[:HAS_POINT {quote: p.quote, passageId: p.passageId}]->(:Point {id: p.id, position: p.position, text: p.text})
