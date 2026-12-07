// Every passage's heading and where it is in the original book: what the page writes under a quote.
MATCH (m:Module)-[:HAS_PASSAGE]->(p:Passage)
RETURN p.id AS id, p.heading AS heading, p.locator AS locator, m.book AS book, m.title AS module
ORDER BY m.position, p.position
