# How well the trace finds a gap

The [README](../README.md#how-well-it-finds-a-gap) compares the trace with a count of misunderstandings on both simulations. This page has Sam, the method, every figure with its interval, the controls, the cases added later, how the trace's rule was chosen, students from a second model, why the graph is walked at all, how long the trace takes, and what the figures do not show.

## Sam

Sam is invented. `studymapper/student.py` answers the questions as a student who never understood one concept, the heap property, would: right 88% of the time on most concepts, 25% on the heap property itself, and 40%, 50% and 60% on the concepts one, two and three links after it. When wrong on those, three times in four it chooses, where there is one, an option whose misunderstanding is about the heap property or a concept between it and the one tested. With the seed in `data/student/sam.json` that gives 257 answers over 10 sessions, the last of them a scripted wrong answer to a question on Dijkstra's running time: the one the page and the demo trace. The trace is never told which concept was planted, and it names the heap property. That shows the query finds a gap when the answers carry its signature. It says nothing yet about real students, whose gaps are rarely a single concept and whose answers are noisier.

## The benchmark

Sam shows the trace finding one planted gap. `uv run --locked python -m studymapper benchmark` asks how often it does, against two methods that never walk the prerequisite links. It makes 53 invented students, one for each concept that has a question two or three links after it. Each is made by Sam's script, with a seed of its own, Sam's chances of a right answer, a gap planted on a different concept, and a last answer that is a scripted wrong one to a question two or three links after the gap. The trace runs on each as the demo runs it (`$need` 3, `$clear` 2, nothing excluded, every answer up to the last counted) and is not told the gap. A student counts as found when the first suspect is the planted gap. Each figure is a count with its 95% Wilson interval, written (percent, low to high). The run is offline, gives the same figures every time and writes nothing into `store/example`. `data/benchmark/results.json` holds the figures, the settings and a row for each student, and the command checks that a run gives exactly those figures.

The trace's rule is not the one this benchmark first ran with. Its threshold and its ranking were chosen after seeing the first run ([how](#how-the-rule-was-chosen)), so the figures below describe a rule fitted to students like these, not a test of one fixed in advance.

| Method | Found | First or second | No gap, accused | Cut off, accused |
|---|---|---|---|---|
| The trace | 40 of 53 | 47 of 53 | 7 of 53 | 5 of 53 |
| Count of misunderstandings | 35 of 53 | not measured | 21 of 53 | 9 of 53 |
| Most wrong answers | 21 of 53 | not measured | 5 of 53 | 0 of 53 |
| Text search, then the record | 4 of 53 | not measured | 1 of 53 | 0 of 53 |

“No gap, accused” counts students for whom the method named a gap when none was planted. “Cut off, accused” counts those for whom it named a gap before their record showed any evidence for or against the planted one.

- **The trace finds the gap for 40 of 53 students (75%, 62% to 85%).** It declined for 4 of 53 (8%, 3% to 18%). Of the 13 it missed, those 4 it declined, 8 got a concept nearer the question than the gap, 8 of 53 (15%, 8% to 27%), and 1 a farther one, 1 of 53 (2%, 0% to 10%). A concept between the gap and the question collects the gap's wrong answers too, and when it outranks the gap the trace blames it. For a gap planted on the priority queue it named Dijkstra's algorithm, one link back, with 3 wrong answers to its own questions and 2 wrong options that show a misunderstanding of it, against the priority queue's 1 right answer, 2 wrong answers and 3 such options. In 9 of the 13 misses the gap was not even a suspect, with fewer than three more answers against it than for it. The gap was first or second of the concepts the trace ranked for 47 of 53 (89%, 77% to 95%). With the gap two links before the question it was found for 27 of 39 (69%, 54% to 81%), and with the gap three links before it for 13 of 14 (93%, 68% to 99%).
- **Where its lead comes from.** The trace finds 5 more gaps than the count of misunderstandings in (a), and all of that lead comes from its ranking, which adds to a suspect's score half of the wrong answers, less the right ones, on the concepts that need it. With the same suspects ranked by score alone it finds 34 here, one fewer than that count. The script that makes these students makes the concepts after a gap go wrong more often, which is exactly what that ranking looks for. So the lead shows that the ranking fits how these students are made. It is not evidence about real students.
- **(a) The concept with the most wrong answers.** The record up to the last answer, each wrong answer counted against the concept its question tests. A concept needs three wrong answers (the trace's `$need`), and a tie goes to the earlier concept in the course. It names the gap for 21 of 53 students (40%, 28% to 53%). The gap shared the most wrong answers with another concept for 20 of 53 (38%, 26% to 51%), and the tie rule gave it to the gap for 17 of those, so most of its finds are the tie rule's. Counting each wrong answer instead against the concept its chosen option's misunderstanding is about finds 35 of 53 (66%, 53% to 77%), 5 fewer than the trace. That form walks no link, but the question writer chose each option's label from the tested concept and the concepts the map links it to, so the map is already in the answers it reads. Besides those 5, the walk accuses fewer students who have no gap (below) and returns the chain, with a quote for each link.
- **(b) A text search.** Search the full-text index on the passages with the stem of the last wrong question and blame the concept the best passage introduces (the earliest in the course, if it introduces several). It names the gap for 1 of 53 (2%, 0% to 10%), and 2 of 53 (4%, 1% to 13%) if the passage is credited with every concept it introduces. The best passage introduces the concept the question tests for 32 of 53 (60%, 47% to 72%), and the gap lies two or three links before that concept, so the question's words are rarely about it. A fairer form takes the 10 best passages, collects the concepts they introduce together with the concept the question tests, and blames the one with the most wrong answers in the record, with the same need of three and the same tie rule as (a). It names the gap for 4 of 53 (8%, 3% to 18%). The gap is among the concepts it chooses from for 12 of 53 (23%, 14% to 36%), and so the search is what limits it: with 20 passages it finds 10 of 53 (19%, 11% to 31%), with 40 passages 20 of 53 (38%, 26% to 51%), and the more passages it reads the closer it gets to (a).
- **When the right result is to name no gap.** The trace says there are not enough answers to tell when no concept it reaches is a suspect: one with at least three more answers against it than for it, and fewer than two right answers since the last one against it. Of 53 students made with the same last session but no gap (88% right everywhere), it declined for 46 of 53 (87%, 75% to 94%) and accused a concept for 7 of 53 (13%, 6% to 25%). Of the 53 gap students cut off with `$asOf` one millisecond before the first answer that counts for or against their gap (after 0 to 214 answers), it declined for 48 of 53 (91%, 80% to 96%) and accused a concept that is not the gap for 5 of 53 (9%, 4% to 20%). The baselines that read the record decline only when no concept has three wrong answers. For the students with no gap they accused 5 of 53 (9%, 4% to 20%) for (a), 21 of 53 (40%, 28% to 53%) for (a) by misunderstanding, 52 of 53 (98%, 90% to 100%) for the top passage, and 1 of 53 (2%, 0% to 10%) for the fairer text search; for the cut-off students 0 of 53 (0%, 0% to 7%), 9 of 53 (17%, 9% to 29%), 52 of 53 (98%, 90% to 100%) and 0 of 53 (0%, 0% to 7%). The plain count (a) and the fairer text search accuse fewer than the trace, and find far fewer gaps.
- **Cutting a link.** For each of the 40 students the trace found, one link on the chain from the question's concept to the gap, drawn at random, was passed in `$excluded` and the trace run again. The diagnosis changed for 28 of 40 (70%, 55% to 82%): for all 27 of 27 (100%, 88% to 100%) where no other route of four links or fewer reached the gap (12 named another concept and 15 declined), and for 1 of the 13 where one did, the other 12 keeping the gap, 12 of 13 (92%, 67% to 99%). In that one the gap was still reached, by a longer route, but the ranking leaves a cut link out as well: the gap's count from the concepts that need it fell from 9 to 7, and a concept between it and the question ranked first.
- **A different map.** The students are made from the map the trace reads, which flatters it. With 10% of the links in use (37 of 366), drawn at random, taken out of what the trace reads, in five draws, it found 34, 31, 32, 33 and 33 of 53; the first draw 34 of 53 (64%, 51% to 76%), against 40. With the 7 links the review rejected put back in use it found 40 of 53 (75%, 62% to 85%), as before. For students made from a map with 37 links set aside (50 students, one for each concept that has a question two or three links after it in that map), the trace on the full map found 37 of 50 (74%, 60% to 84%), against 38 of 50 (76%, 63% to 86%) on the thinner map they came from.

## Cases added after the first result

On its first run the main case came out level: the trace, with the rule it had then, and the count of misunderstandings each found 35 of 53. I designed three more cases after seeing that tie, to ask where the links should matter; read them as that. Their students are invented by the same script from the same map the trace reads, which flatters it. Each keeps the main case's 53 gaps and last questions, and every method sees the same students. Two methods came with them: the trace's counts and its test for a suspect, applied to every concept, and to only those the course introduces no later than the one asked. Both rank by score alone, since the trace's ranking looks along links, and give a tie to the earlier concept in the course.

The trace's rule was changed after these cases were designed, and the figures here are the new rule's. The cases played no part in choosing it, but its ranking reads the concepts that need a suspect, which this script makes go wrong more often after a gap, in every case here. With the first rule the trace found 34, 28 and 23 in the three cases, against 27, 23 and 24 for the best method that reads no link.

| Method | One gap (the main case) | Two gaps: the one behind the question | One gap, no labels | One gap, wrong options at random |
|---|---|---|---|---|
| The trace | 40 of 53 (75%, 62% to 85%) | 36 of 53 (68%, 55% to 79%) | 24 of 53 (45%, 33% to 58%) | 29 of 53 (55%, 42% to 67%) |
| Count of misunderstandings | 35 of 53 (66%, 53% to 77%) | 21 of 53 (40%, 28% to 53%) | cannot run | 15 of 53 (28%, 18% to 42%) |
| Most wrong answers | 21 of 53 (40%, 28% to 53%) | 11 of 53 (21%, 12% to 34%) | 21 of 53 (40%, 28% to 53%) | 20 of 53 (38%, 26% to 51%) |
| Top passage | 1 of 53 (2%, 0% to 10%) | 1 of 53 (2%, 0% to 10%) | 1 of 53 (2%, 0% to 10%) | 1 of 53 (2%, 0% to 10%) |
| Text search with the record | 4 of 53 (8%, 3% to 18%) | 5 of 53 (9%, 4% to 20%) | 4 of 53 (8%, 3% to 18%) | 2 of 53 (4%, 1% to 13%) |
| The trace's counts, every concept | 30 of 53 (57%, 43% to 69%) | 22 of 53 (42%, 29% to 55%) | 21 of 53 (40%, 28% to 53%) | 22 of 53 (42%, 29% to 55%) |
| The trace's counts, course order | 32 of 53 (60%, 47% to 72%) | 27 of 53 (51%, 38% to 64%) | 21 of 53 (40%, 28% to 53%) | 23 of 53 (43%, 31% to 57%) |

Of the three cases, the walk gains most when a student has two gaps and only one is behind the question: it names that one for 36 students, against 21 for the count and at most 27 for any method that reads no link, though the script feeds its ranking there too.

- **Two gaps.** The first gap and the last question are the main case's. The second is drawn from the other concepts gaps are planted on, leaving out those that need the first and every concept the question's concept needs, directly or through others. Sam's script treats both alike. Found means the first suspect is the gap behind the question. The trace only looks back from the question, so it cannot name the other: the case is built to ask for exactly what the links know. The count of misunderstandings named the other gap for 18 students, and the trace's counts in course order for 9. Student by student, the trace found the gap where that count did not for 15, and the reverse for 0; against the counts in course order, 9 and 0.
- **No labels.** The main case's students and answers, unchanged. In the benchmark's copies of the store the links from each misunderstanding to its concept are deleted, and the baselines are given none, so every method sees only right and wrong answers. The count of misunderstandings cannot run. The trace found the gap where the counts in course order did not for 3 students, and the reverse for 0: a small lead, not to be read as a win. It declined for 20 of the 53. Students with no gap are run the same way: the trace accused 1 of 53, the text search with the record 1, the trace's counts in course order 3 and over every concept 4, most wrong answers 5 and the top passage 52.
- **Wrong options at random.** The main case's gaps, questions, seeds and chances of a right answer, but every wrong option, the last included, is drawn at random, so no choice leans towards the gap. The labels are still there to read. The trace found the gap where the counts in course order did not for 8 students, and the reverse for 2. With the first rule the two were level here (23 and 24); the lead came with the new rule, whose ranking reads what the script makes.

## How the rule was chosen

The first run used the trace's first rule: a suspect had at least two answers against it and more against than for, and only a concept with nothing against it was cleared. It found 35 of 53 gaps, as many as the count of misunderstandings, and accused 43 of the 53 students with no gap. The rule was changed after seeing that, which is the wrong order for a test, so this section gives everything that was tried.

Each candidate was run on the main case with six other seeds, 5001 to 5006: 318 students with a gap and 318 with none. The one with the most gaps found, less students with no gap accused, was shipped. A cell reads: gaps found / gap first or second / students with no gap accused / cut-off students accused. The score is the answers against a concept less those for it, and `downstream` is the wrong answers, less the right ones, on the concepts that need it, directly or through one other.

| Rule | The committed seed (53) | Seeds 5001 to 5006 (318) | Found less no-gap accused, of 318 |
|---|---|---|---|
| The first rule | 35 / 44 / 43 / 27 | 195 / 259 / 232 / 102 | −37 |
| The first rule, with the new clearing | 35 / 44 / 43 / 27 | 195 / 259 / 232 / 102 | −37 |
| A: `$need` 3 | 35 / 44 / 19 / 8 | 196 / 259 / 112 / 19 | 84 |
| B: a score of 3 or more | 34 / 44 / 7 / 5 | 185 / 259 / 26 / 9 | 159 |
| C: `$need` 3, a score of 2 or more, ranked with `downstream` | 40 / 48 / 14 / 8 | 222 / 277 / 82 / 16 | 140 |
| A, ranked with `downstream` | 40 / 48 / 19 / 8 | 226 / 277 / 112 / 19 | 114 |
| **B, ranked with `downstream` (shipped)** | 40 / 47 / 7 / 5 | 212 / 279 / 26 / 9 | **186** |
| Count of misunderstandings, needing 2 | 35 / 41 / 52 / 35 | 196 / 241 / 313 / 192 | −117 |
| The same, needing 3 | 35 / 41 / 21 / 9 | 196 / 241 / 141 / 39 | 55 |

**Held back.** Six more seeds, 6001 to 6006, were never used to choose: again 318 students with a gap and 318 with none. On them the shipped rule gave 205 / 275 / 34 / 11, the first rule 198 / 255 / 246 / 113, B (the shipped suspects ranked by score alone) 190 / 255 / 34 / 11, and the count of misunderstandings needing 3, 189 / 245 / 154 / 35. Student by student, only the trace found the gap for 35 and only the count for 19.

What to take from it:

- The lead over the count is all the ranking's: 205 against 189 of 318 with it, 190 against 189 without.
- The student script makes the concepts after a gap go wrong more often, which is exactly what that ranking looks for. None of this is evidence about real students.
- Seed by seed, over these 12 seeds, the trace found between 2 fewer and 8 more gaps than the count.
- The margin of 3 and the weight of a half come from the candidates in the table. Neither was tuned further.

These runs are not part of `benchmark`, and the candidates other than the shipped one are not in the repository. To run the shipped rule on another seed, change `SEED` in `studymapper/benchmark.py`. The shipped rule, the same suspects ranked by score alone, and the count needing 3 were run again on all 12 seeds with the code as it now stands: gaps found, students with no gap accused and the student-by-student counts agree with the figures above. The other figures are as recorded when the rule was chosen.

## A second student model, written separately

On these students the trace found fewer gaps than the count of misunderstandings: 31 of 100 against 47, and 44 against 52 on a held-back seed. It named a wrong concept for 20 against the count's 39 (23 against 37), and named nothing for 49 against 14 (33 against 11). It had a gap first or second for 68 (74).

What this shows: the trace's threshold and ranking were chosen on students from my own script, and on a model I did not write it is more cautious and finds less. What it does not show: how any method does with real students, since one model from one author is not them either, and these are invented too, from the same map and option labels. Nothing in the trace, the other methods or the model was tuned on these students.

The model was written by a different AI coding tool from a brief that held only the course data and the task; it was told to read nothing else. Its docstring says:

> Task files read: INTERFACE.md, inputs/concepts.json, inputs/links.json, inputs/questions.json, inputs/example-record.json, and check.py. Before the brief, the Orca dispatch instructions in ~/.agents/skills/orchestration/SKILL.md were read to obtain the assignment. No outside model or student data was used.

| Method | Found, seed 20261211 | Found, held-back seed 7001 | Wrong concept named | Nothing named | Cut off, accused |
|---|---|---|---|---|---|
| The trace | 31 of 100 (31%, 23% to 41%) | 44 of 100 (44%, 35% to 54%) | 20 / 23 | 49 / 33 | 5 / 6 |
| Count of misunderstandings | 47 of 100 (47%, 38% to 57%) | 52 of 100 (52%, 42% to 62%) | 39 / 37 | 14 / 11 | 21 / 19 |
| Most wrong answers | 34 of 100 (34%, 26% to 44%) | 34 of 100 (34%, 26% to 44%) | 62 / 61 | 4 / 5 | 27 / 23 |
| Text search, then the record | 23 of 100 (23%, 16% to 32%) | 19 of 100 (19%, 12% to 28%) | 65 / 69 | 12 / 12 | 14 / 8 |

The last three columns give the first seed, then the held-back one. Each student lacks one concept or two (39 of the 100 lack two) and naming either counts as found, so there is no student without a gap to count. The brief asked that each record end on a wrong answer to a concept that needs a gap, and for 99 of the 100 a gap lies within the four links the trace follows.

## Why walk the graph at all

The answer is a chain from the question just missed to an earlier concept, with a quote at each step, and one path pattern finds it on the graph that holds the student's answers. At finding the gap alone, the benchmark does not show that real students need the walk. On invented ones the trace finds 40 of 53 planted gaps and counting the misunderstandings behind wrong answers finds 35, but that lead comes from a ranking chosen after the first run, on students whose script feeds it ([how the rule was chosen](#how-the-rule-was-chosen)). What a count cannot give is the chain. A text search with the missed question's words, even reading the record afterwards, finds 4 of 53. No comparison with a model given the textbook has been run.

## How long the trace takes

The trace takes about 90 ms for Sam on the laptop it was timed on, where its first version took about 25, but it no longer slows as a store fills: with 160 students in one store it took the same, where the first version took about 440 ms, and nothing larger was timed.

## What this does not show

The students are invented by a script from the map the trace reads, and when one goes wrong on the gap or a concept one to three links after it, the script picks, three times in four where there is one, a wrong option labelled with the gap or a concept between it and the question: the labels the trace counts. That is the signature the trace is built to find, so 75% is what it does when the answers carry that signature, not an estimate for real students, whose gaps are rarely a single concept and whose answers are noisier. There is one student, one seed and one last question for each gap, so the intervals count the 53 students, not repeated draws. The baselines' rules (the tie rule, the need of three wrong answers, the 10 passages) are mine, set to give them every fair chance, and a different rule would move their figures. The trace's threshold and ranking were chosen after the first run of this benchmark, on students made the same way, and its lead over the count of misunderstandings comes from a ranking that the script feeds. No model ran in it, and no person has checked the questions it uses.
