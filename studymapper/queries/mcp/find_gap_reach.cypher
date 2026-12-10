// Find your own gap, before any wrong answer: how many concepts are in reach of the target (itself and
// every concept it needs within four prerequisite links in use, as find_gap_next.cypher counts them) and
// how many of this student's answers are on them.
MATCH (target:Concept {id: $target})
MATCH path = ALL SHORTEST (target)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)){0,4}(c:Concept)
WITH collect(DISTINCT c.id) AS reachIds
RETURN size(reachIds) AS reach,
  COUNT { MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(:Attempt)-[:ANSWERS]->(:Question)
                -[:TESTS]->(t:Concept) WHERE t.id IN reachIds } AS asked
