// An answer given in a search for the gap under a target: write_attempts.cypher's pattern, with the target's
// concept id kept on the Attempt, so that a later chat can say what this student searched and what came of it.
UNWIND $attempts AS a
MATCH (se:Session {id: a.session}), (q:Question {id: a.question}), (o:Option {id: a.option})
CREATE (se)-[:INCLUDES]->(attempt:Attempt {id: a.id, atMs: a.atMs, correct: a.correct, target: a.target})-[:ANSWERS]->(q)
CREATE (attempt)-[:CHOSE]->(o)
