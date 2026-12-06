# 8. Shortest Paths

From *Algorithms* by Jeff Erickson (https://jeffe.cs.illinois.edu/teaching/algorithms/), CC BY 4.0. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.

## 8 Shortest Paths (chapter introduction)
<!-- passage erickson-8 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=1 -->

Suppose we are given a weighted directed graph G = (V, E, w) with two special vertices, and we want to find the shortest path from a source vertex s to a target vertex t. That is, we want to find the directed path P starting at s and ending at t that minimizes the function

w(P):= Σ_{u→v∈P} w(u→v).

For example, if I want to answer the question “What’s the fastest way to drive from my old apartment in Champaign, Illinois to my wife’s old apartment in Columbus, Ohio?”, I might use a graph whose vertices are cities, edges are roads, weights are driving times, s is Champaign, and t is Columbus. The graph is directed, because driving times along the same road might be different in different directions. (At one time, there was a speed trap on I-70 just east of the Indiana/Ohio border, but only for eastbound traffic.)

## 8.1 Shortest Path Trees
<!-- passage erickson-8.1 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=2 -->

Almost every algorithm known for computing shortest paths from one vertex to another actually solves (large portions of) the following more general single source shortest path or SSSP problem: Find shortest paths from the source vertex s to every other vertex in the graph. This problem is usually solved by finding a shortest path tree rooted at s that contains all the desired shortest paths.

It’s not hard to see that if shortest paths are unique, then they form a tree, because any subpath of a shortest path is itself a shortest path. If there are multiple shortest paths to some vertices, we can always choose one shortest path to each vertex so that the union of the paths is a tree. If there are shortest paths from s to two vertices u and v that diverge, then meet, then diverge again, we can modify one of the paths without changing its length, so that the two paths only diverge once.

Figure 8.1. If s→a→b→c→d→v (solid) and s→a→x→y→d→u (dashed) are shortest paths, then s→a→b→c→d→u (along the top) is also a shortest path.

Although they are both optimal spanning trees, shortest-path trees and minimum spanning trees are very different creatures. Shortest-path trees are rooted and directed; minimum spanning trees are unrooted and undirected. Shortest-path trees are most naturally defined for directed graphs; minimum spanning trees are more naturally defined for undirected graphs. If edge weights are distinct, there is only one minimum spanning tree, but every source vertex induces a different shortest-path tree; moreover, it is possible for every shortest path tree to use a different set of edges from the minimum spanning tree.

## 8.2 Negative Edges
<!-- passage erickson-8.2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=2 -->

For most shortest-path problems, where the edge weights correspond to distance or length or time, it is natural to assume that all edge weights are non-negative, or even positive. However, for many applications of shortest-path algorithms, it is natural to consider edges with negative weight. For example, the weight of an edge might represent the cost of moving from one vertex to another, so negative-weight edges represent transitions with negative cost, or equivalently, transitions that earn a profit.

Figure 8.2. A minimum spanning tree and a shortest path tree of the same undirected graph.

Negative edges are a thorn in the side of most shortest-path problems, because the presence of a negative cycle might imply that shortest paths may not be well-defiend. To be precise, a shortest path from s to t exists if and only if there is at least one path from s to t, but there is no path from s to t that touches a negative cycle. For any path from s to t that touches a negative cycle, there is a shorter path from s to t that goes around the cycle one more time. Thus, if at least one path from s to t touches a negative cycle, there is no shortest path from s to t.

Figure 8.3. There is no shortest walk from s to t.

In part because we need to consider negative edge weights, this chapter explicitly considers only directed graphs. All of the algorithms described here also work for undirected graphs with essentially trivial modifications, if and only if negative edges are prohibited. Correctly handling negative edges in undirected graphs is considerably more subtle. We cannot simply replace every undirected edge with a pair of directed edges, because this would transform any negative edge into a short negative cycle. Subpaths of an undirected shortest path that contains a negative edge are not necessarily shortest paths; consequently, the set of all undirected shortest paths from a single source vertex may not define a tree, even if shortest paths are unique.

Figure 8.4. An undirected graph where shortest paths from s are unique but do not define a tree.

A complete treatment of undirected graphs with negative edges is beyond the scope of this book. I will only mention, for people who want to follow up via Google, that a single shortest path in an undirected graph with negative edges can be computed in O(V E + V^2 log V) time, by a reduction to maximum weighted matching.

## 8.3 The Only SSSP Algorithm
<!-- passage erickson-8.3 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=4 -->

Just like graph traversal and minimum spanning trees, many different SSSP algorithms can be described as special cases of a single generic algorithm, first proposed by Lester Ford in 1956 and independently described by George Dantzig in 1957 and again by George Minty in 1958. Each vertex v in the graph stores two values, which (inductively) describe a tentative shortest path from s to v.

• dist(v) is the length of the tentative shortest s⇝v path, or ∞ if there is no such path.

• pred(v) is the predecessor of v in the tentative shortest s⇝v path, or Null if there is no such vertex.

The predecessor pointers automatically define a tentative shortest-path tree rooted at s; these pointers are exactly the same as the parent pointers in our generic graph traversal algorithm. At the beginning of the algorithm, we initialize the distances and predecessors as follows:

```
InitSSSP(s):
    dist(s) ← 0
    pred(s) ← Null
    for all vertices v ≠ s
        dist(v) ← ∞
        pred(v) ← Null
```

During the execution of the algorithm, an edge u→v is tense if dist(u)+w(u→v) < dist(v). If u→v is tense, the tentative shortest path s⇝v is clearly incorrect, because the path s⇝u→v is shorter. We can correct (or at least improve) this obvious overestimate by relaxing the edge as follows:

```
Relax(u→v):
    dist(v) ← dist(u) + w(u→v)
    pred(v) ← u
```

Now that everything is set up, Ford’s generic algorithm has a simple one-line description:

Repeatedly relax tense edges, until there are no more tense edges.

```
FordSSSP(s):
    InitSSSP(s)
    while there is at least one tense edge
        Relax any tense edge
```

If FordSSSP eventually terminates (because there are no more tense edges), then the predecessor pointers correctly define a shortest-path tree, and each value dist(v) is the actual shortest-path distance from s to v. In particular, if s cannot reach v, then dist(v) = ∞, and if any negative cycle is reachable from s, then the algorithm never terminates. The correctness of Ford’s generic algorithm follows from the following series of simpler claims: 1. At any moment during the execution of the algorithm, for every vertex v, the distance dist(v) is either ∞ or the length of a walk from s to v. This claim can be proved by induction on the number of relaxations.

2. If the graph has no negative cycles, then dist(v) is either ∞ or the length of some simple path from s to v. Specifically, if dist(v) is the length of a walk from s to v that contains a directed cycle, that cycle must have negative length. This claim implies that if G has no negative cycles, the relaxation algorithm eventually halts, because there are only a finite number of simple paths in G.

3. If no edge in G is tense, then for every vertex v, the distance dist(v) is the length of the predecessor path s→...pred(pred(v))→pred(v)→v. Specifically, if v violates this condition but its predecessor pred(v) does not, the edge pred(v)→v is tense.

4. If no edge in G is tense, then for every vertex v, the path of predecessor edges s→...→pred(pred(v))→pred(v)→v is in fact a shortest path from s to v. Specifically, if v violates this condition but its predecessor u in some shortest path does not, the edge u→v is tense. This claim also implies that if G has a negative cycle, then some edge is always tense, so the generic algorithm never halts. So far I haven’t said anything about how to find tense edges, or which tense edge(s) to relax if there is more than one. Just like whatever-first search, there are several different instantiations of Ford’s generic relaxation algorithm. Unlike whatever-first search, however, the efficiency and correctness of each search strategy depends on the structure of the input graph.

The rest of this chapter considers the four most common instantiations of Ford’s algorithm, each of which is the best choice for a different class of input graphs. I’ll leave the remaining details of the generic correctness proof as exercises, and instead give (more informative, self-contained) correctness proofs for each of these four specific algorithms.

## 8.4 Unweighted Graphs: Breadth-First Search
<!-- passage erickson-8.4 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=6 -->

In the simplest special case of the shortest path problem, all edges have weight 1, and the length of a path is just the number of edges. This special case can be solved by a species of our generic graph-traversal algorithm called breadth-first search. Breadth-first search is often attributed to Edward Moore, who described it in 1957 (as “Algorithm A”) as the first published method to find the shortest path through a maze. Especially in the context of VLSI wiring and robot path planning, breadth-first search is sometimes attributed to Chin Yang Lee, who described several applications of Moore’s “Algorithm A” (with proper credit to Moore) in 1961. However, in 1945, more than a decade before Moore considered mazes, Konrad Zuse described an implementation of breadth-first search, as a method to count and label the components of a disconnected graph.

Breadth-first search maintains a first-in-first-out queue of vertices, which initially contains only the source vertex s. At each iteration, the algorithm Pulls a vertex u from the front of the queue and examines each of its outgoing edges u→v. Whenever the algorithm discovers an outgoing tense edge u→v, it relaxes that edge and Pushes vertex v onto the queue. The algorithm ends when the queue becomes empty.

```
BFS(s):
    InitSSSP(s)
    Push(s)
    while the queue is not empty
        u ← Pull()
        for all edges u→v
            if dist(v) > dist(u) + 1 ⟨⟨if u→v is tense⟩⟩
                dist(v) ← dist(u) + 1  ⟨⟨relax u→v⟩⟩
                pred(v) ← u
                Push(v)
```

Breadth-first search is somewhat easier to analyze if we break its execution into phases, by introducing an imaginary token. Before we Pull any vertices, we Push the token into the queue. The current phase ends when we Pull the token out of the queue; we begin the next phase when we Push the token into the queue again. Thus, the first phase consists entirely of scanning the source vertex s. The algorithm ends when the queue contains only the token. The modified algorithm is shown in Figure 8.5, and Figure 8.6 shows an example of this algorithm in action. Let me emphasize that these modifications are merely a convenience for analysis; with or without the token, the algorithm Pushes and Pulls vertices in the same order, scans edges in the same order, and outputs exactly the same distances and predecessors.

```
BFSWithToken(s):
    InitSSSP(s)
    Push(s)
    Push(✠) ⟨⟨start the first phase⟩⟩
    while the queue contains at least one vertex
        u ← Pull()
        if u = ✠
            Push(✠) ⟨⟨start the next phase⟩⟩
        else
            for all edges u→v
                if dist(v) > dist(u) + 1 ⟨⟨if u→v is tense⟩⟩
                    dist(v) ← dist(u) + 1  ⟨⟨relax u→v⟩⟩
                    pred(v) ← u
                    Push(v)
```

Figure 8.5. Breadth-first search with an end-of-phase token (✠); bold red lines are only for analysis.

Figure 8.6. A complete run of breadth-first search in a directed graph. Vertices are pulled from the queue in the order s ✠ b d ✠ c a g ✠ f e ✠ h ✠ ✠, where ✠ is the end-of-phase token. Bold vertices are in the queue at the end of each phase. Bold edges describe the evolving shortest path tree.

Let me emphasize that in the following lemma, dist(v) is just a variable maintained by the algorithm. While dist(v) intuitively represents a tentative shortest-path distance, we cannot assume (yet) that dist(v) is ever actually equal to the true shortest-path distance from s to v. Don’t worry; we’ll get there.

Lemma 8.1. For every integer i ≥ 0 and every vertex v, at the end of the ith phase, either dist(v) = ∞ or dist(v) ≤ i, and v is in the queue if and only if dist(v) = i.

Proof: The proof proceeds by induction on i. The base case i = 0 is straightforward: At the start of the first phase (“at the end of the zeroth phase”), the queue contains only the start vertex s and the token ✠, and InitSSSP just set dist(s) ← 0 and dist(v) ← ∞ for all v ≠ s.

So fix an integer i > 0. The inductive hypothesis implies that at the start of the ith phase, the queue contains every vertex u with dist(u) = i − 1, followed by the token ✠. In other words, the queue looks like this:

## 8.4 Unweighted Graphs: Breadth-First Search (part 2)
<!-- passage erickson-8.4-2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=8 -->

✠ i − 1 i − 1 ... i − 1

Thus, before we Pull the token ✠ from the queue, ending the ith phase, we Pull every vertex u with dist(u) = i − 1.

For each such vertex u, we consider every outgoing edge u→v. If u→v is tense, we set dist(v) ← dist(u) + 1, so that dist(v) = i, and then immediately Push v into the queue. These are the only assignments to distance labels during the ith phase. Thus, by induction, during the entire ith phase, the queue contains some vertices with distance label i − 1, followed by the token, followed by some vertices with distance label i:

i ... i ✠ i − 1 ... i − 1

In particular, just before the ith phase ends, the queue contains the token, followed by some vertices with distance label i.

i i ... i ✠

Moreover, vertex v appears in this final queue if and only if dist(v) was changed during the ith phase. Thus, at the end of the ith phase, the queue contains every vertex v with dist(v) = i. □

Lemma 8.1 implies that the main body of BFS assigns distance labels in nondecreasing order; on the other hand, the distance label dist(v) of each vertex v never increases. It follows that for each vertex v, the line “dist(v) ← dist(u) + 1” is executed at most once, during phase dist(v). Similarly:

• Each predecessor pointer pred(v) is changed at most once, during phase dist(v).

• Each vertex v is Pushed into the queue at most once, during phase dist(v).

• Each vertex u is Pulled from the queue at most once, during phase dist(u)+1.

• For each edge u→v, the comparison “is dist(v) > dist(u) + 1” is performed at most once, during phase dist(u) + 1.

Altogether, these observations imply that breadth-first search runs in O(V + E) time. Intuitively, we can think of the vertices in the queue as a “wavefront” expanding monotonically outward from the source vertex s, passing over each vertex and edge of the graph at most once. This expanding wavefront analogy was already proposed by Chin Yang Lee in 1961, inspired by visualizations produced by his implementation of Moore’s Algorithm A.

These observations also imply that we can replace the condition “if dist(v) > dist(u) + 1” by the (arguably) simpler test “if dist(v) = ∞”. Then distances play the same role as the marks maintained by other graph-traversal algorithms, which ensure that each vertex is visited only once. Specifically, a vertex is “marked” if and only if its distance label is finite.

But we still need to prove that the final distance labels are correct!

Theorem 8.2. When BFS ends, dist(v) is the length of the shortest path in G from s to v, for every vertex v. Proof: Fix an arbitrary vertex v, and consider an arbitrary path v_0→v_1→...→v_ℓ in G, where v_0 = s and v_ℓ = v. I claim that dist(v_j) ≤ j for each index j; in particular dist(v) ≤ ℓ. We can prove this claim by induction on j as follows.

• Trivially dist(v_0) = dist(s) = 0.

• For any index j > 0, the induction hypothesis implies dist(v_{j−1}) ≤ j − 1. Immediately after we Pull vertex v_{j−1} from the queue, either dist(v_j) ≤ dist(v_{j−1}) + 1 already, or we set dist(v_j) ← dist(v_{j−1}) + 1. In either case, we have dist(v_j) ≤ dist(v_{j−1}) + 1 ≤ j.

We just proved that dist(v) is at most the length of an arbitrary path from s to v; it follows that dist(v) is at most the length of the shortest path from s to‘v.

A similar induction proof implies that dist(v) is the length of the predecessor path s→...→pred(pred(v))→pred(v)→v, so this must be the shortest path. □

## 8.5 Directed Acyclic Graphs: Depth-First Search
<!-- passage erickson-8.5 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=10 -->

Shortest paths are also easy to compute in directed acyclic graphs, even when the edges are weighted, and in particular, even when some edges have negative weight. (We don’t have to worry about negative cycles, because by definition, dags don’t have any cycles!) Indeed, this is a completely standard dynamic programming algorithm.

Let G be a directed graph with weighted edges, and let s be the fixed start vertex. For any vertex v, let dist(v) denote the length of the shortest path in G from s to v. This function satisfies the following simple recurrence:

{0 if v = s dist(v) = m_{u→}in_v (dist(u) + w(u→v)) otherwise

In fact, this identity holds for all directed graphs, but it is only a recurrence for directed acyclic graphs. If the input graph G contained a cycle, a recursive evaluation of this function would fall into an infinite loop; however, because G is a dag, each recursive call visits an earlier vertex in topological order.

The dependency graph for this recurrence is the reversal of the input graph G: subproblem dist(v) depends on dist(u) if and only if u→v is an edge in G. Thus, we compute the distance of every in O(V + E) time by performing a depth-first search in the reversal of G and considering vertices in postorder. Equivalently, we can consider the vertices in the original graph G in topological order, as shown in Figure 8.7.

The resulting dynamic-programming algorithm is another example of Ford’s generic relaxation algorithm! To make this connection clearer, we can move the initialization dist(v) outside the main loop and add computation of predecessor pointers, as shown in Figure 8.8. Figure 8.9 shows this algorithm in action.

```
DagSSSP(s):
    for all vertices v in topological order
        if v = s
            dist(v) ← 0
        else
            dist(v) ← ∞
            for all edges u→v
                if dist(v) > dist(u) + w(u→v) ⟨⟨if u→v is tense⟩⟩
                    dist(v) ← dist(u) + w(u→v) ⟨⟨relax u→v⟩⟩
```

Figure 8.7. Computing shortest paths in a dag using dynamic programming

```
DagSSSP(s):
    InitSSSP(s)
    for all vertices v in topological order
        for all edges u→v
            if u→v is tense
                Relax(u→v)
```

Figure 8.8. Computing shortest paths in a dag using Ford’s algorithm. (These are the same algorithm.)

Figure 8.9. Computing shortest paths in a dag, by relaxing incoming edges in topological order. In each iteration, bold edges indicate predecessors, and the bold vertex is about to be scanned. Compare with Figure 8.10. .

DagSSSP differs from breadth-first search and other instances of Ford’s relaxation strategy in one minor respect. Whenever these other shortest-path algorithms consider a vertex, they attempt to relax each of its outgoing edges, intuitively pushing the wavefront forward from the source; whereas, DagSSSP attempts to relax each of the incoming edges of each vertex, intuitively pulling the wavefront forward.

However, if we modify DagSSSP to relax outgoing edges instead of incoming edges, we obtain another algorithm that computes shortest paths in dags in O(V + E) time and that more closely resembles our other shortest-path algorithms.

```
PushDagSSSP(s):
    InitSSSP(s)
    for all vertices u in topological order
        for all outgoing edges u→v
            if u→v is tense
                Relax(u→v)
```

Figure 8.10 shows an execution of this modified algorithm on the same graph as Figure 8.9. The correctness of PushDagSSSP follows immediately from the correctness of Ford’s general relaxation strategy, but it’s not hard to prove correctness directly, by induction over the vertices in topological order.

## 8.6 Best-First: Dijkstra’s Algorithm
<!-- passage erickson-8.6 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=12 -->

If we replace the FIFO queue in breadth-first search with a priority queue, where the key of a vertex v is its tentative distance dist(v), we obtain an algorithm first “published” in 1957 by a team of researchers at the Case Institute of Technology led by Michael Leyzorek, in an annual project report for the Combat Development Department of the US Army Electronic Proving Ground. The same algorithm was independently discovered by Edsger Dijkstra in 1956 (but not published until 1959), again by George Minty some time before 1960, and again by Peter Whiting and John Hillier in 1960. A nearly identical algorithm was also described by George Dantzig in 1958. Although several early sources called it “Minty’s algorithm”, this approach is now universally known as “Dijkstra’s algorithm”, in full accordance with Stigler’s Law. Pseudocode for this algorithm is shown in Figure 8.11.

An easy induction proof implies that, at all times during the execution of this algorithm, an edge u→v is tense if and only if vertex u is either in the priority queue or is the vertex most recently Extracted from the priority queue. Thus, Dijkstra’s algorithm is an instance of Ford’s general strategy, which implies that it correctly computes shortest paths, provided there are no negative cycles in G.

Figure 8.10. Computing shortest paths in a dag, by relaxing outgoing edges in topological order. In each iteration, bold edges indicate predecessors, and the bold vertex is about to be scanned. Compare with Figure 8.9.

```
Dijkstra(s):
    InitSSSP(s)
    Insert(s,0)
    while the priority queue is not empty
        u ← ExtractMin()
        for all edges u→v
            if u→v is tense
                Relax(u→v)
                if v is in the priority queue
                    DecreaseKey(v, dist(v))
                else
                    Insert(v, dist(v))
```

Figure 8.11. Dijkstra’s algorithm.

No Negative Edges

Dijkstra’s algorithm is particularly well-behaved when the input graph has no negative-weight edges. In this setting, the algorithm intuitively expands a wavefront outward from the source vertex s, passing over vertices in increasing order of their distance from s, similarly to breadth-first search. Figure 8.12 shows the algorithm in action.

Figure 8.12. The first four iterations of Dijkstra’s algorithm on a graph with no negative edges. In each iteration, bold edges indicate predecessors; shaded vertices are in the priority queue; and the bold vertex is about to be scanned. The remaining iterations do not change the distances or the shortest-path tree.

We can derive a self-contained proof of correctness for Dijkstra’s algorithm in this setting by formalizing this wavefront intuition. For each integer i, let u_i denote the vertex returned by the ith call to ExtractMin, and let d_i be the value of dist(u_i) just after this Extraction. In particular, we have u_1 = s and d_1 = 0. We cannot assume at this point that the vertices u_i are distinct; in principle, the same vertex might be Extracted more than once.

Lemma 8.3. If G has no negative-weight edges, then for all i < j, we have d_i ≤ d_j.

Proof: Assume G has no negative weight edges. Fix an arbitrary index i; to prove the lemma, it suffices to prove that d_{i+1} ≥ d_i. There are two cases to consider.

• If G contains the edge u_i→u_{i+1}, and this edge is relaxed during the ith iteration of the main loop, then at the end of the ith iteration, we have dist(u_{i+1}) = dist(u_i) + w(u_i→u_{i+1}) ≥ dist(u_i), because all edge weights are non-negative.

• Otherwise, at the start of the ith iteration, u_{i+1} must already be in the priority queue, and it must have priority dist(u_{i+1}) ≥ dist(u_i), because u_i is the vertex returned by ExtractMin. Moreover, dist(u_{i+1}) does not change during the ith iteration.

In both cases, we conclude that d_{i+1} ≥ d_i. The lemma now follows immediately by induction on i. □

Lemma 8.4. If G has no negative-weight edges, each vertex of G is Extracted from the priority queue at most once.

Proof: Suppose v is Extracted more than once. Specifically, suppose v is Extracted in the ith iteration of the main loop, reInserted during the jth iteration, and reExtracted during the kth iteration, for some indices i < j < k. Then in the notation of the previous proof, we have v = u_i = u_k.

The distance label dist(v) never increases. Moreover, dist(v) strictly decreases during the jth iteration, just before v is reInserted. It follows that d_i > d_k. Therefore, by the previous lemma, G has at least one negative-weight edge. □

## 8.6 Best-First: Dijkstra’s Algorithm (part 2)
<!-- passage erickson-8.6-2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=15 -->

Lemma 8.4 immediately implies that each vertex is scanned at most once, and thus that each edge is relaxed at most once. However, unlike in breadth-first search, each distance label dist(v) can change multiple times. The first time dist(v) changes from ∞, we Insert v into the priority queue; after that, each change to dist(v) is followed by a call to DecreaseKey. After v is Extracted from the priority queue, its distance label never changes.

The rest of the correctness proof is almost identical to breadth-first search.

Theorem 8.5. If G has no negative-weight edges, then when Dijkstra ends, dist(v) is the length of the shortest path in G from s to v, for every vertex v.

Proof: Fix an arbitrary vertex v, and consider an arbitrary path v_0→v_1→...→v_ℓ in G, where v_0 = s and v_ℓ = v. For any index j, let L_j denote the length of the subpath v_0→v_1→...→v_j. We prove by induction that dist(v_j) ≤ L_j for all j.

• Trivially dist(v_0) = dist(s) = 0 = L_0.

• For any index j > 0, the induction hypothesis implies dist(v_{j−1}) ≤ L_{j−1}. Immediately after we Pull vertex v_{j−1} from the queue, either dist(v_i) ≤ dist(v_{j−1})+w(v_{j−1}→v_j) already, or we set dist(v_i) ← dist(v_{j−1})+w(v_{j−1}→v_j). In either case, we have

dist(v_j) ≤ dist(v_{j−1}) + w(v_{j−1}→v_j) ≤ L_{j−1} + w(v_{j−1}→v_j) = L_j.

We just proved that dist(v) is at most the length of every path from s to v; it follows that dist(v) is at most the length of the shortest path from s to v.

On the other hand, a similar induction proof implies that dist(v) is the length of the predecessor path s→...→pred(pred(v))→pred(v)→v. □

It remains only to bound the algorithm’s running time. Altogether Dijkstra performs at most E DecreaseKey operations, and at most V Insert and ExtractMin operations. Thus, if we implement the underlying priority queue using a standard binary heap, which supports each operation in O(log V) time, Dijkstra runs in O(E log V) time.

If we know in advance that our input graphs will never have negative edges, we can simplify Dijkstra’s algorithm slightly, by Inserting every vertex into the priority queue in the initialization phase, and then only calling DecreaseKey in the main loop, as shown in Figure 8.13. This is the version of Dijkstra’s algorithm presented by most algorithms textbooks, Wikipedia, and even Dijkstra’s original paper; it’s also the version of Dijkstra’s algorithm that I described as “best-first search” in Chapter 5.

```
NonnegativeDijkstra(s):
    InitSSSP(s)
    for all vertices v
        Insert(v, dist(v))
    while the priority queue is not empty
        u ← ExtractMin()
        for all edges u→v
            if u→v is tense
                Relax(u→v)
                DecreaseKey(v, dist(v))
```

Figure 8.13. Dijkstra’s algorithm very slightly simplified for graphs without negative edges. Differences from Dijkstra are bold red.

Negative Edges

However, NonnegativeDijkstra does not correctly compute shortest paths in graphs with negative edges. Moreover, even when all edge weights are positive, NonnegativeDijkstra is no faster than Dijkstra (either in theory or in practice). For both of these reasons, I think Dijkstra is more deserving of the name “Dijkstra’s algorithm” than NonnegativeDijkstra. Even Edsger Dijkstra would have agreed that a correct algorithm that is sometimes (and in practice, rarely) slow is better than a fast algorithm that doesn’t always work!

Unfortunately, when the input graph has negative edges, the familiar “expanding wavefront” intuition is no longer accurate. The same vertex can be Extracted multiple times; the same edge can be relaxed multiple times; and distances might not be discovered in increasing order. Figure 8.15 shows an example execution where the top left vertex is Extracted six times, and the top three edges are each relaxed twice.

For graphs without negative cycles, but no other restrictions on edge weights, the worst-case running time of Dijkstra is actually exponential. Figure 8.14 shows particularly simple family of graphs (due to Douglas Shier and Christoph Witzgall) that forces Dijkstra to perform Θ(2^{V/2}) relaxations. A more complex family of graphs (which I’ll leave as an exercise) forces Θ(2^V) relaxations, which is the worst possible. In practice, however, Dijkstra’s algorithm is usually fast even for graphs with negative edges.

Figure 8.14. A directed graph with negative edges that forces DIJKSTRA to run in exponential time.

## 8.7 Relax ALL the Edges: Bellman-Ford
<!-- passage erickson-8.7 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=17 -->

The simplest implementation of Ford’s generic shortest-path algorithm was first sketched by Alfonso Shimbel in 1954, described in more detail by Edward Moore in 1957, and independently rediscovered by Max Woodbury and George Dantzig in 1957, by Richard Bellman in 1958, and by George Minty in 1958. (Neither Woodbury and Dantzig nor Minty published their algorithms.) In full compliance with Stigler’s Law, the algorithm is almost universally known as Bellman-Ford, because Bellman explicitly used Ford’s 1956 formulation of relaxing edges, although some authors refer to “Bellman-Kalaba” and a few early sources refer to “Bellman-Shimbel”.

Figure 8.15. A complete run of Dijkstra’s algorithm on a graph with negative edges. At each iteration, bold edges indicate predecessors; shaded vertices are in the priority queue; and the bold vertex is the next to be scanned. Compare with Figure 8.17.

The Shimbel / Moore / Woodbury-Dantzig / Bellman-Ford / Kalaba / Minty / Brosh algorithm can be summarized in one line:

Bellman-Ford: Relax ALL the tense edges, then recurse.

```
BellmanFord(s)
    InitSSSP(s)
    while there is at least one tense edge
        for every edge u→v
            if u→v is tense
                Relax(u→v)
```

The following lemma is the key to proving both correctness and efficiency of Bellman-Ford. For every vertex v and non-negative integer i, let dist_{≤i}(v) denote the length of the shortest walk in G from s to v consisting of at most i edges. In particular, dist_{≤0}(s) = 0 and dist_{≤0}(v) = ∞ for all v ≠ s.

Lemma 8.6. For every vertex v and non-negative integer i, after i iterations of the main loop of BellmanFord, we have dist(v) ≤ dist_{≤i}(v).

Proof: The proof proceeds by induction on i. The base case i = 0 is trivial, so assume i > 0. Fix a vertex v, and let W be the shortest walk from s to v consisting of at most i edges (breaking ties arbitrarily). By definition, W has length dist_{≤i}(v). There are two cases to consider.

• Suppose W has no edges. Then W must be the trivial walk from s to s, so v = s and dist_{≤i}(s) = 0. We set dist(s) ← 0 in InitSSSP, and dist(s) can never increase, so we always have dist(s) ≤ 0.

• Otherwise, let u→v be the last edge of W. The induction hypothesis implies that after i − 1 iterations, dist(u) ≤ dist_{≤i−1}(u). During the ith iteration of the outer loop, when we consider the edge u→v in the inner loop, either dist(v) < dist(u) + w(u→v) already, or we set dist(v) ← dist(u) + w(u→v). In both cases, we have dist(v) ≤ dist_{≤i−1}(u) + w(u→v) = dist_{≤i}(v). As usual, dist(v) cannot increase (although dist(v) might decrease further before the ith iteration of the outer loop ends).

In both cases, we conclude that dist(v) ≤ dist_{≤i}(v) at the end of the ith iteration. □

If the input graph has no negative cycles, the shortest walk from s to any other vertex is a simple path with at most V − 1 edges; it follows that Bellman-Ford halts with the correct shortest-path distances after at most V −1 iterations. Said differently, if any edge is still tense after V − 1 iterations, then the input graph must contain a negative cycle! Thus, we can rewrite the algorithm more concretely as follows:

```
BellmanFord(s)
    InitSSSP(s)
    repeat V − 1 times
        for every edge u→v
            if u→v is tense
                Relax(u→v)
    for every edge u→v
        if u→v is tense
            return “Negative cycle!”
```

Each iteration of the inner loop trivially requires O(E) time, so the overall algorithm runs in O(VE) time. Thus, Bellman-Ford is always efficient, even if the graph has negative edges, and in fact even if the graph has negative cycles.

If all edge weights are non-negative, however, Dijkstra’s algorithm is faster, at least in the worst case. (In practice, Dijkstra’s algorithm is often faster than Bellman-Ford even for graphs with negative edges.)

Moore’s Improvement

Neither Moore nor Bellman described the Bellman-Ford algorithm in the form I’ve presented here. Moore presented his version of the algorithm ("Algorithm D") in the same paper that proposed breadth-first search ("Algorithm A") for unweighted graphs; indeed, the two algorithms are nearly identical. Although Moore’s algorithm has the same O(V E) worst-case running time as BellmanFord, it is often significantly faster in practice, intuitively because it avoids checking edges that are “obviously” not tense.

Moore derived his weighted shortest-path algorithm by making two modifications to breadth-first search. First, replace each “+1” with “+w(u→v)" in the innermost loop, to take the edge weights into account. Second, check whether a vertex is already in the FIFO queue before Inserting it, so that the queue always contains at most one copy of each vertex.

Following our earlier analysis of breadth-first search, I’ll introduce a “token” ✠ to break the execution of the algorithm into phases. Just like breadth-first search, each phase begins when the token is Pushed into the queue, and ends when the token is Pulled out of the queue again. Just like BFS, the algorithm ends when the queue contains only the token. The resulting algorithm is shown in Figure 8.16.

```
Moore(s):
    InitSSSP(s)
    Push(s)
    Push(✠) ⟨⟨start the first phase⟩⟩
    while the queue contains at least one vertex
        u ← Pull()
        if u = ✠
            Push(✠) ⟨⟨start the next phase⟩⟩
        else
            for all edges u→v
                if u→v is tense
                    Relax(u→v)
                    if v is not already in the queue
                        Push(v)
```

Figure 8.16. Moore’s shortest-path algorithm. Bold red lines involving the token ✠ are only for analysis.

Because the queue contains at most one copy of each vertex at any time, each vertex is Pulled from the queue at most once in each phase, and therefore each edge u→v is checked for tenseness at most once in each phase. Moreover, every edge that is tense when a phase begins is relaxed during that phase. (Some edges that become tense during the phase might also be relaxed during that phase, and some relaxed edges might become tense again in the same phase.) Thus, Moore can be viewed as a refinement of BellmanFord that uses a queue to maintain tense edges, rather than testing every edge by brute force. In particular, a similar inductive proof establishes the following analogue of Lemma 8.6:

Lemma 8.7. For every vertex v and non-negative integer i, after i phases of Moore, we have dist(v) ≤ dist_{≤i}(v).

## 8.7 Relax ALL the Edges: Bellman-Ford (part 2)
<!-- passage erickson-8.7-2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/08-sssp.pdf#page=21 -->

Thus, if the input graph has no negative cycles, Moore halts after at most V − 1 phases. In each phase, we scan each vertex at most once, so we relax each edge at most once, so the worst-case running time of a single phase is O(E). Thus, the overall running time of Moore is O(VE). In practice, however, Moore often computes shortest paths considerably faster than BellmanFord, because it only scans an edge u→v if dist(u) was changed in the previous phase.

If the input graph contains a negative cycle, Moore never halts. Fortunately, like BellmanFord, it is easy to modify Moore’s algorithm to report negative cycles if they exist. Perhaps the easiest modification is to actually maintain a token, and count the number of times the token is Pulled from the queue. Then the input graph contains a negative cycle if and only if the queue is non-empty immediately after the token is Pulled for the (V − 1)th time.

Figure 8.17. A complete run of Moore’s algorithm on a directed graph with negative edges. Nodes are pulled from the queue in the order s ✠ a b c ✠ d f ✠ d e ✠ d ✠ ✠, where ✠ is the end-of-phase token. At the start of each phase, bold edges indicate predecessors, and shaded vertices are in the vertex queue. Compare with Figures 8.6 and 8.15.

Dynamic Programming Formulation

Like almost everything else with his name on it, Richard Bellman derived the “Bellman-Ford” shortest-path algorithm via dynamic programming. As usual, we need to start with a recursive definition of shortest path distances. It’s tempting to use the same identity that we exploited for directed acyclic graphs:

{0 if v = s dist(v) = m_{u→}in_v (dist(u) + w(u→v)) otherwise

Unfortunately, if the input graph is not a dag, this recurrence doesn’t work! Suppose the input graph contains the directed cycle u→v→w→u. To compute dist(w) we first need dist(v), and to compute dist(v) we first need dist(u), but to compute dist(u) we first need dist(w). If the input graph has any directed cycles, we get stuck in an infinite loop!

To support a proper recurrence, we need to add an additional structural parameter to the distance function, which decreases monotonically at each recursive call, defined so that the function is trivial to evaluate when the parameter reaches 0. Bellman chose the maximum number of edges as this additional parameter.

As in our earlier analysis, let dist_{≤i}(v) denote the length of the shortest walk from s to v consisting of at most i edges. Bellman observed that this function obeys the following Bellman’s equation recurrence:

dist_{≤i}(v) = 0 if i = 0 and v = s; ∞ if i = 0 and v ≠ s; min{dist_{≤i−1}(v), min_{u→v} (dist_{≤i−1}(u) + w(u→v))} otherwise

Let’s assume that the graph has no negative cycles, so our goal is to compute dist_{≤V−1}(v) for every vertex v. Here is a straightforward dynamic-programming evaluation of this recurrence, where dist[i, v] stores the value of dist_{≤i}(v). Correctness of the final shortest-path distances follows from the correctness of the recurrence, and the O(V E) running time is obvious. This is essentially how Bellman presented his shortest-path algorithm.

```
BellmanFordDP(s)
    dist[0, s] ← 0
    for every vertex v ≠ s
        dist[0, v] ← ∞
    for i ← 1 to V − 1
        for every vertex v
            dist[i, v] ← dist[i − 1, v]
            for every edge u→v
                if dist[i, v] > dist[i − 1, u] + w(u→v)
                    dist[i, v] ← dist[i − 1, u] + w(u→v)
```

We can transform this dynamic programming algorithm into our original formulation of BellmanFord through a short series of minor optimizations. First, each iteration of the outermost loop considers each edge u→v exactly once, but the order in which we consider those edges doesn’t actually matter. Thus, we can safely remove one level of indentation from the last three lines! The modified algorithm may consider edges in a different order, but it still correctly computes dist_{≤i}(v) for all i and v.

```
BellmanFordDP2(s)
    dist[0, s] ← 0
    for every vertex v ≠ s
        dist[0, v] ← ∞
    for i ← 1 to V − 1
        for every vertex v
            dist[i, v] ← dist[i − 1, v]
        for every edge u→v
            if dist[i, v] > dist[i − 1, u] + w(u→v)
                dist[i, v] ← dist[i − 1, u] + w(u→v)
```

Next we change the indices in the last two lines from i − 1 to i. This change may cause the distances dist[i, v] to approach the true shortest-path distances more quickly than before, but the algorithm correctly computes the true shortest path distances. Instead of dist[i, v] = dist_{≤i}(v), we now have dist[i, v] ≤ dist_{≤i}(v) for all i and v, mirroring Lemmas 8.6 and 8.7.

```
BellmanFordDP3(s)
    dist[0, s] ← 0
    for every vertex v ≠ s
        dist[0, v] ← ∞
    for i ← 1 to V − 1
        for every vertex v
            dist[i, v] ← dist[i − 1, v]
        for every edge u→v
            if dist[i, v] > dist[i, u] + w(u→v) ⟨⟨not i − 1!⟩⟩
                dist[i, v] ← dist[i, u] + w(u→v) ⟨⟨not i − 1!⟩⟩
```

But this algorithm is a little silly. In the ith iteration of the outermost loop, we first copy the (i − 1)th row of the array dist[·,·] to the ith row, and then modify the elements of the ith row. So we really don’t need a two-dimensional array at all; the iteration index i is completely redundant! In our final modification, we maintain only a one-dimensional array of tentative distances.

```
BellmanFordFinal(s)
    dist[s] ← 0
    for every vertex v ≠ s
        dist[v] ← ∞
    for i ← 1 to V − 1
        for every edge u→v
            if dist[v] > dist[u] + w(u→v)
                dist[v] ← dist[u] + w(u→v)
```

This final dynamic programming algorithm is almost identical to our original formulation of BellmanFord! The first three lines initialize the shortest path distances, and the last two lines relax the edge u→v if that edge is tense. BellmanFordFinal is missing only two features of our earlier formulation: It does not maintain predecessor pointers or detect negative cycles. Fortunately, adding those features is straightforward.
