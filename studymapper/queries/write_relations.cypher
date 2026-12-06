// The other relations between concepts: a part, a kind, an example, a contrast, what a concept is
// analysed with, what follows from it, or another connection in the text's own words. The type comes
// from extract.RELATION_CHOICES, a fixed table, never from a model's answer. Created whole, so the
// store's constraints see the quote, the passage and (for RELATED_TO) the phrase at once.
UNWIND $relations AS r
MATCH (a:Concept {id: r.from}), (b:Concept {id: r.to})
CREATE (a)-[:$(r.type) {quote: r.quote, passageId: r.passageId, phrase: r.phrase}]->(b)
