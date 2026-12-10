// A student and their study sessions. `invented` is true for the example's student, Sam.
CREATE (s:Student {id: $student.id, name: $student.name, about: $student.about, invented: true})
WITH s
UNWIND $sessions AS se
CREATE (s)-[:HAD]->(:Session {id: se.id, startMs: se.startMs})
