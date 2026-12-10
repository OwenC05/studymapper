// One study session for a student, made by a server over MCP at the first answer of its chat. The same
// pattern as the page's study loop (web/static/study.js, WRITE_SESSION).
MATCH (s:Student {id: $student})
CREATE (s)-[:HAD]->(:Session {id: $session, startMs: $startMs})
