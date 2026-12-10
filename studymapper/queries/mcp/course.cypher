// The course this store holds, for the server's instructions to name it.
MATCH (c:Course)
RETURN c.id AS id, c.title AS title
ORDER BY c.id
