// One question as the student saw it: its options in order, which is right, the misunderstanding behind
// each wrong one and the concept it is about, and why the right answer is right, in the passage's words.
MATCH (q:Question {id: $question})-[:TESTS]->(c:Concept)
MATCH (q)-[:HAS_OPTION]->(o:Option)
OPTIONAL MATCH (o)-[:SHOWS]->(m:Misconception)-[:ABOUT]->(about:Concept)
WITH q, c, o, m, about ORDER BY o.position
WITH q, c, collect({id: o.id, position: o.position, text: o.text, correct: o.correct,
                    misconception: m.text, about: about.id, aboutName: about.name}) AS options
OPTIONAL MATCH (p:Passage {id: q.passageId})<-[:HAS_PASSAGE]-(module:Module)
RETURN q.id AS id, q.stem AS stem, q.reason AS reason, q.quote AS quote, q.passageId AS passageId,
  p.heading AS heading, module.book AS book, c.id AS concept, c.name AS conceptName, options
