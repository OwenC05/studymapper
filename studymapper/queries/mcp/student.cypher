// The student a chat over MCP answers as, if the store holds them: whether a script gave their answers.
MATCH (s:Student {id: $id})
RETURN s.invented AS invented
