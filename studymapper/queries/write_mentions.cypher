// A passage that names an earlier concept only in passing, with the words that do it.
UNWIND $mentions AS m
MATCH (p:Passage {id: m.passageId}), (c:Concept {id: m.to})
CREATE (p)-[:MENTIONS {quote: m.quote}]->(c)
