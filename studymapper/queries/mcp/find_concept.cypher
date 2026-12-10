// Concepts whose name, id or summary holds the words a student used, case ignored: the most words found
// first, then the most in the name, then the book's order. With no words, the concepts with questions that
// have the most behind them. Each with where the book introduces it and how many concepts it needs within
// four prerequisite links in use, as find_gap_next.cypher counts its reach.
MATCH (m:Module)-[:HAS_PASSAGE]->(p:Passage)-[:INTRODUCES]->(c:Concept)
WITH c, m, p, toLower(c.name) AS name, toLower(c.name + ' ' + c.id + ' ' + coalesce(c.summary, '')) AS hay
WITH c, m, p, size([w IN $words WHERE name CONTAINS w]) AS inName, size([w IN $words WHERE hay CONTAINS w]) AS found
WHERE (size($words) = 0 AND EXISTS { (:Question)-[:TESTS]->(c) }) OR found > 0
MATCH path = ALL SHORTEST (c)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)){0,4}(x:Concept)
WITH c, m, p, inName, found, count(DISTINCT x) - 1 AS needs
RETURN c.id AS id, c.name AS name, m.book AS book, p.id AS passageId, p.heading AS heading, needs
ORDER BY found DESC, inName DESC, CASE WHEN size($words) = 0 THEN -needs ELSE 0 END, c.position, c.id
LIMIT 8
