// Quiz questions. Each TESTS one concept and keeps why its right answer is right, with the words of the
// passage that support it (the quote is null when the proposed one was not found in that passage).
UNWIND $questions AS q
MATCH (c:Concept {id: q.concept})
CREATE (:Question {id: q.id, position: q.position, stem: q.stem, reason: q.reason,
                   passageId: q.passageId, quote: q.quote})-[:TESTS]->(c)
