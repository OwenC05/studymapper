// A student and their study sessions. Every student written here is marked `invented: true`: all are made up.
CREATE (s:Student {id: $student.id, name: $student.name, about: $student.about, invented: true})
WITH s
UNWIND $sessions AS se
CREATE (s)-[:HAD]->(:Session {id: se.id, startMs: se.startMs})
