# Tutor context for one wrong answer

A human or model tutor can use this pack to follow one wrong answer back to an earlier idea. It shows the question, the chosen and right options, and the first concepts in the trace's own order. For the first concept, it gives the textbook's words for each link, the student's answers up to that moment, and a passage to reread. StudyMapper prints the pack locally and never sends it to a model.

## Run it

```sh
uv run --locked python -m studymapper context
```

The default is Sam's latest wrong answer. Use `--student ID` to select a student, `--attempt ID` to select one of that student's wrong answers, and `--store PATH` to open another store. With `--format json`, the pack is JSON and the final line gives the word counts in plain text.

## Sam's pack

```text
# Tutor context for Sam

Sam is an invented student. StudyMapper never sends this pack to a model.

## Wrong answer on 2026-12-04 UTC (`sam-a257`)

On a graph with no negative edges, Dijkstra may change a vertex's distance label many times, yet each binary-heap operation is charged O(log V) rather than O(log E). Why is that justified?

- **Chosen option** Only ExtractMin takes logarithmic time in a binary heap, while Insert and DecreaseKey take constant time
- **Right option** Each vertex is Inserted only once and later label changes use DecreaseKey, so the heap never holds more than V items

## Concepts in trace order

| Concept | Verdict | Right | Wrong | Wrong choices elsewhere | Right since last evidence against | Score | Net wrong on later concepts |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Heap property | suspect | 1 | 2 | 7 | 0 | 8 | 3 |
| BinaryHeap | suspect | 1 | 2 | 2 | 0 | 3 | -1 |

## Chain to the first concept

Dijkstra running time with a binary heap -> BinaryHeap -> Heap property

**Dijkstra running time with a binary heap** uses **BinaryHeap**

> if we implement the underlying priority queue using a standard binary heap, which supports each operation in O(log V) time, Dijkstra runs in O(E log V) time.

[Algorithms, 8.6 Best-First: Dijkstra’s Algorithm (part 2)](https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=15) (`erickson-8.6-2`)

**BinaryHeap** uses **Heap property**

> At this point, all that remains is to ensure that we maintain the heap property.

[Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree](https://opendatastructures.org/ods-python/10_1_BinaryHeap_Implicit_Bi.html) (`ods-10.1`)

## Answers that bear on this chain

- 2026-11-24 | Wrong | Heap property (`sam-a087`) | Wrong choice about Heap property. Believes a heap keeps all its elements in sorted order.
- 2026-11-24 | Wrong | Heap property (`sam-a088`) | Wrong choice about Heap property. Believes every value on a deeper level is at least as large as every value on a shallower level.
- 2026-11-24 | Right | BinaryHeap (`sam-a089`)
- 2026-11-24 | Wrong | BinaryHeap (`sam-a090`) | Wrong choice about Heap property. Believes the heap property orders a node's two children relative to each other.
- 2026-11-24 | Wrong | BinaryHeap remove (trickle down) (`sam-a093`) | Wrong choice about Heap property. Believes a heap keeps all of its elements in fully sorted order.
- 2026-11-24 | Wrong | BinaryHeap remove (trickle down) (`sam-a094`) | Wrong choice about Heap property. Believes the heap property requires parents to be larger than their children.
- 2026-11-24 | Wrong | MeldableHeap (`sam-a097`) | Wrong choice about Heap property. Believes the larger value belongs at the root of the merged heap.
- 2026-11-24 | Wrong | Randomized merge(h1,h2) (`sam-a100`) | Wrong choice about Heap property. Believes either node may be the root no matter which value is smaller.
- 2026-11-24 | Wrong | MeldableHeap operations via merge (`sam-a101`) | Wrong choice about Heap property. Believes a node can sit above smaller values, ignoring that the smallest value must be at the root.
- 2026-12-02 | Right | Dijkstra running time with a binary heap (`sam-a223`)
- 2026-12-02 | Right | Dijkstra running time with a binary heap (`sam-a224`)
- 2026-12-04 | Wrong | BinaryHeap (`sam-a238`) | Wrong choice about BinaryHeap. Believes add(x) runs in constant time because it only writes x to a[n].
- 2026-12-04 | Right | Heap property (`sam-a239`)
- 2026-12-04 | Wrong | Dijkstra running time with a binary heap (`sam-a249`) | Wrong choice about BinaryHeap. Believes a binary heap's cost per operation depends on the sign of the keys it stores.
- 2026-12-04 | Wrong | BinaryHeap remove (trickle down) (`sam-a254`) | Wrong choice about Heap property. Believes the last array element is already small enough to stay at the root.
- 2026-12-04 | Wrong | Dijkstra running time with a binary heap (`sam-a257`) | Wrong choice about BinaryHeap. Believes only removal from a binary heap needs a logarithmic sift, while adding or changing a key is constant time.

## Passage to reread

[Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree](https://opendatastructures.org/ods-python/10_1_BinaryHeap_Implicit_Bi.html) (`ods-10.1`)

> Our first implementation of a (priority) Queue is based on a technique that is over four hundred years old. Eytzinger's method allows us to represent a complete binary tree as an array by laying out the nodes of the tree in breadth-first order (see Section 6.1.2). In this way, the root is stored at position 0, the root's left child is stored at position 1, the root's right child at position 2, the left child of the left child of the root is stored at position 3, and so on. See Figure 10.1.
>
> Figure 10.1: Eytzinger's method represents a complete binary tree as an array.
>
> If we apply Eytzinger's method to a sufficiently large tree, some patterns emerge. The left

This pack: 816 words. The chapters it draws on: 8686 words. The whole course: 32466 words.
```

The score adds wrong answers and wrong choices elsewhere, then subtracts right answers. The last column counts wrong minus right answers on concepts that depend on this one, up to two links away. The descriptions of wrong choices come from the options the student picked.

Whitespace separates words in all three counts. The first counts the printed pack in the chosen format, including its markup, up to the size line. A chapter counts once if it introduces a concept on the first chain or supplies a quote for a link. Chapter and course totals cover the passage text held in the store.

## What the pack leaves out

The pack keeps at most two concepts and follows only the first chain so a tutor can examine one explanation at a time. It leaves out unrelated attempts and later answers because the trace uses the evidence available for that chain when the student answered. The reread stops after the first 120 words of the passage that introduces the first concept. Its locator leads to the original section.

Sam is an invented student whose answers come from a script. Whether the pack helps a real student learn remains open. Models checked a sample of the map's links. Both links on Sam's chain still await a model or human check. A tutor can use the citations to judge each link against the book. See [how the map was checked](checking-the-map.md).
