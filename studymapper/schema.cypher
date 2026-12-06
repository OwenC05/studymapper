// The schema of a StudyMapper store. `build-example` runs it once, on a new and empty store.
// One statement per semicolon-terminated line block; lines starting with // are comments.

// Every node has an id that is a node key: always present, never shared.
CREATE CONSTRAINT course_id IF NOT EXISTS FOR (n:Course) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT module_id IF NOT EXISTS FOR (n:Module) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT passage_id IF NOT EXISTS FOR (n:Passage) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT concept_id IF NOT EXISTS FOR (n:Concept) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT point_id IF NOT EXISTS FOR (n:Point) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT question_id IF NOT EXISTS FOR (n:Question) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT option_id IF NOT EXISTS FOR (n:Option) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT misconception_id IF NOT EXISTS FOR (n:Misconception) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT student_id IF NOT EXISTS FOR (n:Student) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT session_id IF NOT EXISTS FOR (n:Session) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT attempt_id IF NOT EXISTS FOR (n:Attempt) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT preference_id IF NOT EXISTS FOR (n:Preference) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT diagnosis_id IF NOT EXISTS FOR (n:Diagnosis) REQUIRE n.id IS NODE KEY;
CREATE CONSTRAINT source_id IF NOT EXISTS FOR (n:Source) REQUIRE n.id IS NODE KEY;

// Times are whole milliseconds, and every answer and every diagnosis has one.
CREATE CONSTRAINT attempt_at_integer IF NOT EXISTS FOR (n:Attempt) REQUIRE n.atMs IS :: INTEGER;
CREATE CONSTRAINT attempt_at_present IF NOT EXISTS FOR (n:Attempt) REQUIRE n.atMs IS NOT NULL;
CREATE CONSTRAINT diagnosis_at_integer IF NOT EXISTS FOR (n:Diagnosis) REQUIRE n.atMs IS :: INTEGER;
CREATE CONSTRAINT diagnosis_at_present IF NOT EXISTS FOR (n:Diagnosis) REQUIRE n.atMs IS NOT NULL;

// A prerequisite link always says what kind it is, whether it is in use,
// and which words in which passage it rests on. So does a concept's point.
CREATE CONSTRAINT requires_kind IF NOT EXISTS FOR ()-[r:REQUIRES]-() REQUIRE r.kind IS NOT NULL;
CREATE CONSTRAINT requires_status IF NOT EXISTS FOR ()-[r:REQUIRES]-() REQUIRE r.status IS NOT NULL;
CREATE CONSTRAINT requires_quote IF NOT EXISTS FOR ()-[r:REQUIRES]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT requires_passage IF NOT EXISTS FOR ()-[r:REQUIRES]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT has_point_quote IF NOT EXISTS FOR ()-[r:HAS_POINT]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT has_point_passage IF NOT EXISTS FOR ()-[r:HAS_POINT]-() REQUIRE r.passageId IS NOT NULL;

// The other relations between concepts rest on the text in the same way. The trace back does not
// follow them. RELATED_TO also keeps the text's own linking words, and a passing mention runs
// from the passage that makes it.
CREATE CONSTRAINT part_of_quote IF NOT EXISTS FOR ()-[r:PART_OF]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT part_of_passage IF NOT EXISTS FOR ()-[r:PART_OF]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT kind_of_quote IF NOT EXISTS FOR ()-[r:KIND_OF]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT kind_of_passage IF NOT EXISTS FOR ()-[r:KIND_OF]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT example_of_quote IF NOT EXISTS FOR ()-[r:EXAMPLE_OF]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT example_of_passage IF NOT EXISTS FOR ()-[r:EXAMPLE_OF]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT contrasts_with_quote IF NOT EXISTS FOR ()-[r:CONTRASTS_WITH]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT contrasts_with_passage IF NOT EXISTS FOR ()-[r:CONTRASTS_WITH]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT analysed_with_quote IF NOT EXISTS FOR ()-[r:ANALYSED_WITH]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT analysed_with_passage IF NOT EXISTS FOR ()-[r:ANALYSED_WITH]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT leads_to_quote IF NOT EXISTS FOR ()-[r:LEADS_TO]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT leads_to_passage IF NOT EXISTS FOR ()-[r:LEADS_TO]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT related_to_quote IF NOT EXISTS FOR ()-[r:RELATED_TO]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT related_to_passage IF NOT EXISTS FOR ()-[r:RELATED_TO]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT related_to_phrase IF NOT EXISTS FOR ()-[r:RELATED_TO]-() REQUIRE r.phrase IS NOT NULL;
CREATE CONSTRAINT mentions_quote IF NOT EXISTS FOR ()-[r:MENTIONS]-() REQUIRE r.quote IS NOT NULL;

// Search: words in a passage's heading or text, and a student's answers by time.
CREATE FULLTEXT INDEX passage_text IF NOT EXISTS FOR (n:Passage) ON EACH [n.heading, n.text];
CREATE INDEX attempt_at IF NOT EXISTS FOR (n:Attempt) ON (n.atMs);
