// The student's own words on a concept, in this chat's session, as the page's study loop writes them
// (web/static/study.js, WRITE_EXPLANATION). markedBy says who ticked the key points: the student's assistant.
MATCH (se:Session {id: $session}), (c:Concept {id: $concept})
CREATE (se)-[:WROTE]->(:Explanation {id: $id, atMs: $atMs, text: $text, markedBy: 'assistant'})-[:EXPLAINS]->(c)
