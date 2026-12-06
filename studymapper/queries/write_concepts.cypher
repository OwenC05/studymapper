// Concepts, in order of introduction, each tied to the passage that introduces it.
// The quote on INTRODUCES is that passage's own words, or null when the proposed quote was not found.
UNWIND $concepts AS c
MATCH (passage:Passage {id: c.passageId})
MERGE (concept:Concept {id: c.id})
SET concept.name = c.name,
    concept.summary = c.summary,
    concept.position = c.position
MERGE (passage)-[introduces:INTRODUCES]->(concept)
SET introduces.quote = c.quote
