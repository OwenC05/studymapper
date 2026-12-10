// Every concept's id and name, in the book's order: what a server over MCP checks a concept id against.
MATCH (c:Concept)
RETURN c.id AS id, c.name AS name
ORDER BY c.position
