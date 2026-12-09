# Attribution

The example course in `data/sources/`, and the passages stored from it in `store/example/`, is made from two openly licensed textbooks. StudyMapper's own code is under the MIT licence ([LICENSE](LICENSE)); the textbook text keeps its own licence, as set out here. Neither author has reviewed or endorsed StudyMapper.

## Open Data Structures (in pseudocode), by Pat Morin

- Edition 0.1Gβ: https://opendatastructures.org/ods-python/
- Licence: Creative Commons Attribution 2.5 Canada (CC BY 2.5 CA), https://creativecommons.org/licenses/by/2.5/ca/
- From opendatastructures.org: "The book and accompanying source code are free (libre and gratis) and are released under a Creative Commons Attribution License. Users are free to copy, distribute, use, and adapt the text and source code, even commercially." And: "The only condition on these rights is attribution: you must acknowledge that the derived work contains code and/or text from opendatastructures.org."
- This work contains text from opendatastructures.org.
- Used: sections 1.2, 1.3.1, 1.3.3 and 1.5 of chapter 1 (Introduction); chapter 2 (Array-Based Lists), sections 2.1 to 2.4; chapter 3 (Linked Lists), sections 3.1 and 3.2; chapter 6 (Binary Trees), sections 6.1 and 6.2; chapter 10 (Heaps), sections 10.1 and 10.2; chapter 12 (Graphs), sections 12.1 to 12.3. Each chapter's introduction is included where one is listed.

## Algorithms, by Jeff Erickson

- 1st edition, June 2019. © Copyright 2019 Jeff Erickson. The book's page: https://jeffe.cs.illinois.edu/teaching/algorithms/
- Licence: Creative Commons Attribution 4.0 International (CC BY 4.0), https://creativecommons.org/licenses/by/4.0/
- From the book's page: "If you redistribute any of this material, please include a link back to this web page". The direct link, https://jeffe.cs.illinois.edu/teaching/algorithms/, is above and in every module file taken from the book. The shortcut address the page also offers answered "not found" on 9 December 2026, so it is not used here.
- Used: chapter 5 (Basic Graph Algorithms), sections 5.1 to 5.7; chapter 6 (Depth-First Search), its introduction and sections 6.1, 6.2, 6.3, 6.5 and 6.6, leaving out 6.4 (Memoization and Dynamic Programming); chapter 8 (Shortest Paths), its introduction and sections 8.1 to 8.7.

## What was changed

- The text was taken from the published pages (Open Data Structures) and chapter PDFs (Algorithms), converted to plain text by [tools/fetch_sources.py](tools/fetch_sources.py), and cut into one passage per section. A long section is split into numbered parts. Each passage records the page or section it comes from.
- Mathematics is written as plain Unicode text. Display formulas from Algorithms are close to the original but not exact, and a few were corrected by hand from the published pages (`MANUAL_FIXES` in the tool).
- Left out: exercises, figures (their captions are kept as paragraphs), footnotes, chapter epigraphs, and the pseudocode listings of Open Data Structures, which are published as images whose text alternative is cut short. The pseudocode in Algorithms is kept as text.
- Small capitals in Algorithms appear in title case (for example Push and Pull).
- The words were not otherwise rewritten.
