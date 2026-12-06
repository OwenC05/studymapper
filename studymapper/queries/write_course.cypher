// A course and its modules, in order. Each module names the book it comes from and that book's licence.
MERGE (course:Course {id: $course.id})
SET course.title = $course.title,
    course.attribution = $course.attribution
WITH course
UNWIND $modules AS m
MERGE (module:Module {id: m.id})
SET module.title = m.title,
    module.position = m.position,
    module.book = m.book,
    module.sourceUrl = m.sourceUrl,
    module.licence = m.licence,
    module.attribution = m.attribution
MERGE (course)-[:HAS_MODULE]->(module)
