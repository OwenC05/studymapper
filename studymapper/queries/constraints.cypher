// The rules Relate keeps on the store: it refuses any write that would break one.
SHOW CONSTRAINTS YIELD name, type, entityType, labelsOrTypes, properties
RETURN name, type, entityType, labelsOrTypes, properties
ORDER BY entityType DESC, labelsOrTypes[0], name
