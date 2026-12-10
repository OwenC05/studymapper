// Find your own gap, when find_gap_result.cypher names none: how many concepts are in reach of the target (itself
// and every concept it needs within four prerequisite links in use, as find_gap_next.cypher counts them), how many
// of this student's answers are on them, and how many of those were wrong. With wrong answers there but no gap
// named, every concept they got wrong has since been answered right: no gap is left.
MATCH (target:Concept {id: $target})
MATCH path = ALL SHORTEST (target)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)){0,4}(c:Concept)
WITH collect(DISTINCT c.id) AS reachIds
RETURN size(reachIds) AS reach,
  COUNT { MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(:Attempt)-[:ANSWERS]->(:Question)
                -[:TESTS]->(t:Concept) WHERE t.id IN reachIds } AS asked,
  COUNT { MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(x:Attempt)-[:ANSWERS]->(:Question)
                -[:TESTS]->(t:Concept) WHERE t.id IN reachIds AND x.correct = false } AS wrong
