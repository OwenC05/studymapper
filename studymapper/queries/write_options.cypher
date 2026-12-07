// The four options of each question, in the order the student sees them. One is right.
UNWIND $options AS o
MATCH (q:Question {id: o.question})
CREATE (q)-[:HAS_OPTION]->(:Option {id: o.id, position: o.position, text: o.text, correct: o.correct})
