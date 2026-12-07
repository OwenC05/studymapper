// What kinds of relationship the store holds, between which kinds of node, and how many of each.
MATCH (a)-[r]->(b)
RETURN labels(a)[0] AS from, type(r) AS type, labels(b)[0] AS to, count(*) AS count
ORDER BY count DESC, type, from, to
