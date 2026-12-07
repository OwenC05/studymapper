// Each wrong option SHOWS the misunderstanding that leads a student to choose it, and that misunderstanding
// is ABOUT one concept: the one the question tests, or one the map says it builds on. So a wrong choice is
// evidence about a concept that the trace back can count, with no model at run time.
UNWIND $misconceptions AS m
MATCH (o:Option {id: m.option}), (c:Concept {id: m.about})
CREATE (o)-[:SHOWS]->(:Misconception {id: m.id, text: m.text})-[:ABOUT]->(c)
