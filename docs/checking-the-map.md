# Checking the map

Code keeps a concept, link or relation only when its quote is found word for word in the passage it names, and a test checks the quotes in the store again. Whether a link is right is a separate question. Three independent reviews check it, each by a different Claude model (Opus 5.5, Sonnet 5.5 and Fable 5.2). Each reads both concepts and the full passages and applies the same written rule, which judges the link, not its quote, and the majority decides.

## The link checks

- **First check.** A random sample of 40 of the 432 links the first prompt made (seed 20261206). Of the 40 links, 30 were judged right: 75%, with a 95% interval of 60% to 86%. 31 of the 40 verdicts were unanimous. Most of the 10 wrong links leaned on a concept that the text mentions only in passing (an example, a contrast, an aside) or that only the analysis of a concept needs.
- **The change.** The prompt that proposes links was made stricter: it now names those cases and leaves them out. Rerun on the whole course, it kept 1 of those 10 wrong links and 27 of the 30 right ones, and made 373 links in all.
- **Second check.** A fresh random sample of 80 of the 373 links (`uv run --locked python -m studymapper review-sample --size 80 --seed 20261207`). Of the 80 links, 74 were judged right: 92%, with a 95% interval of 85% to 96%. 76 of the 80 verdicts were unanimous. A reviewer could also mark a verdict not sure: 24 of the 74 had at least one reviewer who did, and 4 had all three.
- **What the change dropped.** Mixed blind into the second check were 40 of the 98 links that the first prompt made and the stricter one does not. Of the 40 dropped links, 13 were judged right: 32%, with a 95% interval of 20% to 48%. 31 of the 40 verdicts were unanimous. So the change removed about two wrong links for every right one it lost.
- **Recall check.** For 20 concepts drawn at random, the same three models each listed, without seeing the map, the earlier concepts that each one needs first. At least two of them agreed on 60 such needs. The map has a direct link for 48 of them and reaches 52 by following its links in use, as the trace back does; the first prompt's map reached 55.

## What the checks are worth

These are models' checks, not a person's, and a Claude model also proposed the links, so the figures may flatter the map. Nor are the reviewers always consistent: in the second check all three rejected the link from the random-walk lemma to external nodes, yet two of them listed it as a need in the recall check. Of the 373 links in the store, 103 have been checked; the 7 whose latest verdict is wrong stay in the store, marked rejected, so the trace back does not follow them. The other 270 links are unchecked, the two on Sam's chain among them.

The other relations are unchecked too, and the trace back does not follow them. Each prerequisite link also records what the relations step calls the same pair (`typedAs`). That did not pick out wrong links: of the 20 sampled links it calls a passing mention, a contrast, an example, an analysis-only need or a reverse dependency, 2 were judged wrong, against 4 of the other 60.

[`data/review/`](../data/review/) holds every vote and reason, and the instructions the reviewers were given. `tools/review.py` draws the samples, writes the packets the reviewers read and counts their answers.

## The questions

For each concept, Claude (`claude-opus-5-5`) wrote three multiple-choice questions from the concept's passages: 351 in all, each with its reason and a quote from the passage it rests on. Each wrong option is the answer of a student with one particular misunderstanding, stored with the concept that misunderstanding is about: for 572 of the 1,053 wrong options it is the concept tested, and for 481 an earlier concept that one builds on. That is what lets a wrong answer to one question count against another concept. The model also listed 437 key points that a student's own explanation of a concept should contain, for the study loop. All 351 questions' quotes are in the passages they name, word for word, and code refused any key point whose quote was not.

On 10 December 2026, models read all 351 questions against the textbooks after a model found the ArrayStack error on the page. Eight question stems, one explanation and one marked option were reworded to match the books, and the affected recordings preserve the original wording of all ten changes under `corrections`. Of the 285 questions with a single longest option, that option is correct in 126 (44%), compared with 25% for a random choice.
