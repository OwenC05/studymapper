// What a server needs to number this student's new nodes on: every session, attempt and explanation id
// that starts with the student's id, and the latest time any of them holds.
RETURN
  COLLECT { MATCH (se:Session) WHERE se.id STARTS WITH $prefix RETURN se.id } AS sessions,
  COLLECT { MATCH (a:Attempt) WHERE a.id STARTS WITH $prefix RETURN a.id } AS attempts,
  COLLECT { MATCH (e:Explanation) WHERE e.id STARTS WITH $prefix RETURN e.id } AS explanations,
  COLLECT { MATCH (:Student {id: $student})-[:HAD]->(se:Session) RETURN se.startMs } +
  COLLECT { MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt) RETURN a.atMs } +
  COLLECT { MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:WROTE]->(e:Explanation) RETURN e.atMs } AS times
