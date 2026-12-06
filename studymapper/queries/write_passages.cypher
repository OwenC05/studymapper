// The passages of one module, in order, each with where to find it in the original.
MATCH (module:Module {id: $moduleId})
UNWIND $passages AS p
MERGE (passage:Passage {id: p.id})
SET passage.heading = p.heading,
    passage.text = p.text,
    passage.position = p.position,
    passage.locator = p.locator
MERGE (module)-[:HAS_PASSAGE]->(passage)
