// Every answer: in which session, to which question, which option was chosen, whether it was right, and when.
UNWIND $attempts AS a
MATCH (se:Session {id: a.session}), (q:Question {id: a.question}), (o:Option {id: a.option})
CREATE (se)-[:INCLUDES]->(attempt:Attempt {id: a.id, atMs: a.atMs, correct: a.correct})-[:ANSWERS]->(q)
CREATE (attempt)-[:CHOSE]->(o)
