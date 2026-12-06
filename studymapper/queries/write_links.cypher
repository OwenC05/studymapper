// Prerequisite links: the later concept REQUIRES the earlier one, with the words that show it.
// Created whole, so the store's constraints see kind, status, quote and passageId at once.
UNWIND $links AS l
MATCH (later:Concept {id: l.from}), (earlier:Concept {id: l.to})
CREATE (later)-[:REQUIRES {kind: l.kind, origin: l.origin, status: l.status,
                           quote: l.quote, passageId: l.passageId}]->(earlier)
