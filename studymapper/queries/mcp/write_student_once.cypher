// The student a chat over MCP answers as, made the first time the server opens their store. Unlike
// write_student.cypher, `invented` is given: false for a person answering through their own assistant,
// true for a script. A student already there is left as it is, and what it holds is returned.
MERGE (s:Student {id: $id})
ON CREATE SET s.name = $name, s.about = $about, s.invented = $invented
RETURN s.id AS id, s.name AS name, s.invented AS invented
