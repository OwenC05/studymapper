# 5. Basic Graph Algorithms

From *Algorithms* by Jeff Erickson (https://jeffe.cs.illinois.edu/teaching/algorithms/), CC BY 4.0. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.

## 5.1 Introduction and History
<!-- passage erickson-5.1 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=1 -->

A graph is a collection of pairs—pairs of integers, pairs of people, pairs of cities, pairs of stars, pairs of countries, pairs of scientific papers, pairs of web pages, pairs of game positions, pairs of recursive subproblems, even pairs of graphs. Mirroring the most common method for visualizing graphs, the underlying objects being paired are usually called vertices or nodes, and the pairs themselves are called edges or arcs, but in fact the objects and pairs can be anything at all.

One of the earliest examples of graphs are road networks and maps thereof. Roman engineers constructed a network of more than 400 000 km of public roads across Europe, western and central Asia, and northern Africa during the height of the Roman empire. Travelers on the road network would carry itineraria, which were either simple lists or more pictorial representations of the landmarks and distances along various roads. The Tabula Peutingeriana, a 13th-century scroll depicting the entire Roman cursus publicus, is widely believed to be a medieval copy of a 5th-century revision of a 1st-century itinerarium pictum, commissioned during the reign of Augustus Caesar. The Peutinger Table is not a geographically accurate map—historians debate whether it qualifies as a “map” at all!—but an abstract representation of the road network, similar to a modern subway map. Cities along each road are indicated by kinks in the curve representing that road; the names of these cites and the lengths of road segments between them are also indicated on the map. Thus, the map contains enough information to find the shortest route between any two cities in the 5th-century Roman empire. See Figure 5.1.

Figure 5.1. A small excerpt of Konrad Miller’s 1872 restoration of the Tabula Peutingeriana, showing the Roman road from modern-day Birten (Veteribus, top left) through Köln (Agripina) and Bonn (Bonnae) to Mainz (Mogontiaco, top right), with branches to Trier (Avg Tresvirorvm, center) and Metz (Matricorvm, bottom center). (See Image Credits at the end of the book.)

One of the oldest classical applications of graphs—and specifically trees—is in representing genealogies. Complex family “trees” have been used for centuries to settle legal questions about marriage, inheritance, and royal succession. Civil law in the Roman empire, later adopted as canon law by the early Catholic Church, forbade marriage between first cousins or closer relatives. In the early ninth century, the Church changed both the required distance and the method of computation. Where the Roman computatio legalis required the sum of the distances to the nearest common ancestor to be at least four, the newer computatio canonica required the maximum of the two distances to be at least seven. In 1215, bowing to practical considerations (and actual practice), the Church relaxed the minimum required distance for marriage to four. The left diagram in Figure 5.2 illustrates a particularly convoluted case: Tirius and Theburga marry and have a son Gaius, after which Tirius dies; Theburga then marries Lothar, bears him a son, and dies; finally, Lothar and Bertha marry and have a daughter Gemma. Can Gaius’s son legally marry Gemma’s daughter?

Figure 5.2. Two diagrams describing a complex marriage case, from an anonymous 15th-century treatise on Johannes Andreae’s Super arboribus consanguinitatis et affinitatis, an early 14th-century treatise on canon law. (See Image Credits at the end of the book.)

In the late 1600s, French mathematician Pierre Varignon developed a graphical method for finding the equilibrium position of a tree-like network of ropes under tension, building on earlier work by Simon Stevin published a century earlier. Varignon observed that when the ropes are at equilibrium, one can draw a graph whose edges are segments parallel to the ropes, with lengths equal to the forces along those ropes, such that the ropes meeting at any point in the network define a closed cycle in the graph. Varignon’s method of “graphical statics” was not published in complete detail until 1725, two years after his death. These graphs are now known as reciprocal force diagrams or Maxwell-Cremona diagrams, after James Clerk Maxwell and Luigi Cremona, who (along with Carl Culmann and others) developed a rich theory of reciprocal diagrams in the late 1800s.

Figure 5.3. Reciprocal force diagrams (dotted), from Varignon’s posthumous Nouvelle mécanique, ou statique, dont le projet fut donné en MDCLXXXVII [New mechanics, or statics, whose project was given in 1687] (See Image Credits at the end of the book.)

Of course, there are many other familiar examples of graphs, like board games (dating to antiquity); vertices and edges of convex polyhedra (formally studied by ancient Greek philosophers, but much older); visualizations of star patterns (already developed in East Asia by the 7th century ce); knight’s tours (described by al-Adli, Rudrat.a, al-Suli, and others in the 9th and 10th centuries), mazes (introduced in their modern form by Giovanni Fontana circa 1420); geodetic triangulations (introduced by Gemma Frisius in 1533, and used to calculate the circumference of the earth by Willebrod Snell in 1615 and to define the meter in 1799), Leonhard Euler’s well-known partial solution to the Bridges of Königsburg puzzle (1735); telegraph and other communication networks (first proposed in 1753, developed by Ronalds, Schilling, Gauss, Weber, and others in the early 1800s, and deployed worldwide by the late 1800s); electrical circuits (formalized in the early 1800s by Ohm, Maxwell, Kirchhoff, and others); molecular structural formulas (introduced independently by August Kekulé in 1857 and Archibald Couper in 1858); social networks (first studied in the mid-1930s by sociologist Jacob Moreno); digital electronic circuits (proposed by Charles Sanders Peirce in 1886, and cast into their modern form by Claude Shannon in 1937); and yeah, okay, if you insist, the modern internet.

The word “graph” for the abstract mathematical was coined by James Sylvester in 1878, who adapted Kekulé’s “chemicographs” to describe certain algebraic invariants, at the suggestion of his colleague William Clifford. The word “tree” was first used for connected acyclic graphs by Arthur Cayley in 1857, although the abstract concept of trees had already been used by Gustav Kirchhoff and Karl von Staudt ten years earlier. The zeroth book on graph theory was published by André Sainte-Laguë in 1926; Dénes Kőnig published the first graph theory book ten years later.

## 5.2 Basic Definitions
<!-- passage erickson-5.2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=4 -->

Formally, a (simple) graph is a pair of sets (V, E), where V is an arbitrary non-empty finite set, whose elements are called vertices or nodes, and E is a set of pairs of elements of V, which we call edges. In an undirected graph, the edges are unordered pairs, or just sets of size two; I usually write uv instead of {u, v} to denote the undirected edge between u and v. In a directed graph, the edges are ordered pairs of vertices; I usually write u→v instead of (u, v) to denote the directed edge from u to v.

Following standard (but admittedly confusing) practice, I will also use V to denote the number of vertices in a graph, and E to denote the number of edges. Thus, in any undirected graph we have 0 ≤ E ≤ (V choose 2), and in any directed graph we have 0 ≤ E ≤ V(V − 1).

The endpoints of an edge uv or u→v are its vertices u and v. We distinguish the endpoints of a directed edge u→v by calling u the tail and v the head.

The definition of a graph as a pair of sets forbids multiple undirected edges with the same endpoints, or multiple directed edges with the same head and the same tail. (The same directed graph can contain both a directed edge u→v and its reversal v→u.) Similarly, the definition of an undirected edge as a set of vertices forbids an undirected edge from a vertex to itself. Graphs without loops and parallel edges are often called simple graphs; non-simple graphs are sometimes called multigraphs. Despite the formal definitional gap, most algorithms for simple graphs extend to multigraphs with little or no modification, and for that reason, I see no need for a formal definition here.

For any edge uv in an undirected graph, we call u a neighbor of v and vice versa, and we say that u and v are adjacent. The degree of a node is its number of neighbors. In directed graphs, we distinguish two kinds of neighbors. For any directed edge u→v, we call u a predecessor of v, and we call v a successor of u. The in-degree of a vertex is its number of predecessors; the out-degree is its number of successors.

A graph G′ = (V′, E′) is a subgraph of G = (V, E) if V′ ⊆ V and E′ ⊆ E. A proper subgraph of G is any subgraph other than G itself.

A walk in an undirected graph G is a sequence of vertices, where each adjacent pair of vertices are adjacent in G; informally, we can also think of a walk as a sequence of edges. A walk is called a path if it visits each vertex at most once. For any two vertices u and v in a graph G, we say that v is reachable from u if G contains a walk (and therefore a path) between u and v. An undirected graph is connected if every vertex is reachable from every other vertex. Every undirected graph consists of one or more components, which are its maximal connected subgraphs; two vertices are in the same component if and only if there is a path between them.

A walk is closed if it starts and ends at the same vertex; a cycle is a closed walk that enters and leaves each vertex at most once. An undirected graph is acyclic if no subgraph is a cycle; acyclic graphs are also called forests. A tree is a connected acyclic graph, or equivalently, one component of a forest. A spanning tree of an undirected graph G is a subgraph that is a tree and contains every vertex of G. A graph has a spanning tree if and only if it is connected. A spanning forest of G is a collection of spanning trees, one for each component of G.

Directed graphs require slightly different definitions. A directed walk is a sequence of vertices v_0→v_1→v_2→...→v_ℓ such that v_{i−1}→v_i is a directed edge for every index i; directed paths and directed cycles are defined similarly. Vertex v is reachable from vertex u in a directed graph G if and only if G contains a directed walk (and therefore a directed path) from u to v. A directed graph is strongly connected if every vertex is reachable from every other vertex. A directed graph is acyclic if it does not contain a directed cycle; directed acyclic graphs are often called dags.

## 5.3 Representations and Examples
<!-- passage erickson-5.3 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=6 -->

The most common way to visually represent graphs is by drawing them. A drawing of a graph maps each vertex to a point in the plane (typically drawn as a small circle or some other shape) and each edge to a curve or straight line segment between the two vertices. A graph is planar if it has a drawing where no two edges cross; such a drawing is also called an embedding. The same graph can have many different drawings, so it is important not to confuse a particular drawing with the graph itself. In particular, planar graphs can have non-planar drawings!

Figure 5.4. Two drawings of the same disconnected planar graph with 13 vertices, 19 edges, and two components. Only the drawing on the left is an embedding.

However, drawings are far from the only useful representation of graphs. For example, the intersection graph of a collection of geometric objects has a node for every object and an edge for every intersecting pair of objects. Whether a particular graph can be represented as an intersection graph depends on what kind of object you want to use for the vertices. Different types of objects—line segments, rectangles, circles, etc.—define different classes of graphs. One particularly useful type of intersection graph is an interval graph, whose vertices are intervals on the real line, with an edge between any two intervals that overlap.

Figure 5.5. The graph in Figure 5.4 is also the intersection graph of (a) a set of line segments and (b) a set of circles.

Another good example is the dependency graph of a recursive algorithm. Dependency graphs are directed acyclic graphs. The vertices are all the distinct recursive subproblems that arise when executing the algorithm on a particular input. There is an edge from one subproblem to another if evaluating the second subproblem requires a recursive evaluation of the first. For example, for the Fibonacci recurrence

F_n = 0 if n = 0, 1 if n = 1, F_{n−1} + F_{n−2} otherwise,

the vertices of the dependency graph are the integers 0,1,2,..., n, and the edges are the pairs (i − 1)→i and (i − 2)→i for every integer i between 2 and n.

Figure 5.6. The dependency graph of the Piṅgala-Fibonacci recurrence.

As a more complex example, recall the recurrence for the edit distance problem from Chapter 3:

Edit(i, j) = i if j = 0; j if i = 0; min{Edit(i − 1, j) + 1, Edit(i, j − 1) + 1, Edit(i − 1, j − 1) + [A[i] ≠ B[j]]} otherwise

The dependency graph of this recurrence is an m × n grid of vertices (i, j) connected by vertical edges (i − 1, j)→(i, j), horizontal edges (i, j − 1)→(i, j), and diagonal edges (i −1, j −1)→(i, j). Dynamic programming works efficiently for any recurrence that has a reasonably small dependency graph; a proper evaluation order ensures that each subproblem is visited after its predecessors.

Figure 5.7. The dependency graph of the edit distance recurrence.

Another interesting example is the configuration graph of a game, puzzle, or mechanism like tic-tac-toe, checkers, the Rubik’s Cube, the Tower of Hanoi, or a Turing machine. The vertices of the configuration graph are all the valid configurations of the puzzle; there is an edge from one configuration to another if it is possible to transform one configuration into the other with a single simple “move”. (Obviously, the precise definition depends on what moves are allowed.) Even for reasonably simple mechanisms, the configuration graph can be extremely complex, and we typically only have access to local information about the configuration graph.

Figure 5.8. The configuration graph of the 4-disk Tower of Hanoi.

Configuration graphs are close relatives of the game trees we considered in Chapter 2, but with one crucial difference. Each state of a game appears exactly once in its configuration graph, but can appear many times in its game tree. In short, configuration graphs are memoized game trees!

Finite-state automata used in formal language theory can be modeled as labeled directed graphs. Recall that a deterministic finite-state automaton is formally defined as a 5-tuple M = (Σ, Q, s, A,δ), where Σ is a finite set called the alphabet, Q is a finite set of states, s ∈ Q is the start state, A ⊆ Q is the set of accepting states, and δ: Q × Σ → Q is a transition function. But it is often more useful to think of M as a directed graph G_M whose vertices are the states Q, and whose edges have the form q→δ(q, a) for every state q ∈ Q and symbol a ∈ Σ. Basic questions about the language L(M) accepted by M can then be phrased as questions about the graph G_M. For example, L(M) = ∅ if and only if no accepting state/vertex is reachable from the start state/vertex s.

Finally, sometimes one graph can be used to implicitly represent other larger graphs. A good example of this implicit representation is the subset construction, which is normally used to convert NFAs into DFAs, but can be applied to arbitrary directed graphs as follows. Given any directed graph G = (V, E), we can define a new directed graph G′ = (2^V, E′) whose vertices are all subsets of vertices in V, and whose edges E′ are defined as follows:

E′:= {A→B | u→v ∈ E for some u ∈ A and v ∈ B}

We can mechanically translate this definition into an algorithm to construct G′ from G, but strictly speaking, this construction is unnecessary, because G is already an implicit representation of G′.

It’s important not to confuse any of these examples/representations with the actual formal definition: A graph is a pair of sets (V, E), where V is an arbitrary non-empty finite set, and E is a set of pairs (either ordered or unordered) of elements of V. In short: A graph is a set of pairs of things.

## 5.4 Data Structures
<!-- passage erickson-5.4 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=9 -->

In practice, graphs are usually represented by one of two standard data structures: adjacency lists and adjacency matrices. At a high level, both data structures are arrays indexed by vertices; this requires that each vertex has a unique integer identifier between 1 and V. In a formal sense, these integers are the vertices.

Adjacency Lists

By far the most common data structure for storing graphs is the adjacency list. An adjacency list is an array of lists, each containing the neighbors of one of the vertices (or the out-neighbors if the graph is directed). For undirected graphs, each edge uv is stored twice, once in u’s neighbor list and once in v’s neighbor list; for directed graphs, each edge u→v is stored only once, in the neighbor list of the tail u. For both types of graphs, the overall space required for an adjacency list is O(V + E).

There are several different ways to represent these neighbor lists, but the standard implementation uses a simple singly-linked list. The resulting data structure allows us to list the (out-)neighbors of a node v in O(1 + deg(v)) time; just scan v’s neighbor list. Similarly, we can determine whether u→v is an edge in O(1 + deg(u)) time by scanning the neighbor list of u. For undirected graphs, we can improve the time to O(1 + min{deg(u), deg(v)}) by simultaneously scanning the neighbor lists of both u and v, stopping either when we locate the edge or when we fall of the end of a list.

Figure 5.9. An adjacency list for our example graph.

Of course, linked lists are not the only data structure we could use; any other structure that supports searching, listing, insertion, and deletion will do. For example, we can reduce the time to determine whether uv is an edge to O(1+log(deg(u))) by using a balanced binary search tree to store the neighbors of u, or even to O(1) time by using an appropriately constructed hash table.

One common implementation of adjacency lists is the adjacency array, which uses a single array to store all edge records, with the records of edges incident to each vertex in a contiguous interval, and with a separate array storing the index of the first edge incident to each vertex. Moreover, it is useful to keep the intervals for each vertex in sorted order, as shown in Figure 5.10, so that we can check in O(logdeg(u)) time whether two vertices u and v are adjacent.

Adjacency Matrices

The other standard data structure for graphs is the adjacency matrix, first proposed by Georges Brunel in 1894. The adjacency matrix of a graph G is a V × V matrix of 0s and 1s, normally represented by a two-dimensional array A[1.. V,1.. V], where each entry indicates whether a particular edge is present in G. Specifically, for all vertices u and v:

• if the graph is undirected, then A[u, v]:= 1 if and only if uv ∈ E, and

Figure 5.10. An abstract adjacency array for our example graph, and its actual implementation as a pair of integer arrays.

• if the graph is directed, then A[u, v]:= 1 if and only if u→v ∈ E.

For undirected graphs, the adjacency matrix is always symmetric, meaning A[u, v] = A[v, u] for all vertices u and v, because uv and vu are just different names for the same edge, and the diagonal entries A[u, u] are all zeros. For directed graphs, the adjacency matrix may or may not be symmetric, and the diagonal entries may or may not be zero.

Figure 5.11. An adjacency matrix for our example graph.

Given an adjacency matrix, we can decide in Θ(1) time whether two vertices are connected by an edge just by looking in the appropriate slot in the matrix. We can also list all the neighbors of a vertex in Θ(V) time by scanning the corresponding row (or column). This running time is optimal in the worst case, but even if a vertex has few neighbors, we still have to scan the entire row to find them all. Similarly, adjacency matrices require Θ(V^2) space, regardless of how many edges the graph actually has, so they are only space-efficient for very dense graphs.

## 5.4 Data Structures (part 2)
<!-- passage erickson-5.4-2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=12 -->

Comparison

Table 5.1 summarizes the performance of the various standard graph data structures. Stars^∗ indicate expected amortized time bounds for maintaining dynamic hash tables.

In light of this comparison, one might reasonably wonder why anyone would ever use an adjacency matrix; after all, adjacency lists with hash tables support the same operations in the same time, using less space. The main reason is that for sufficiently dense graphs, adjacency matrices are simpler and more efficient in practice, because they avoid the overhead of chasing pointers and computing hash functions; they’re just contiguous blocks of memory.

Similarly, why would anyone use linked lists in an adjacency list structure to store neighbors, instead of balanced binary search trees or hash tables? Although the primary reason in practice is almost surely tradition—If they were good enough for Donald Knuth’s code, they should be good enough for yours!—there are more principled arguments. One is that standard adjacency lists are in fact good enough for most applications. Most standard graph algorithms never (or rarely) actually ask whether an arbitrary edge is present or absent, or attempt to insert or delete edges, and so optimizing the data structures to support those operations is unnecessary.

But in my opinion, the most compelling reason for both standard data structures is that many graphs are implicitly represented by adjacency matrices and standard adjacency lists. For example:

• Intersection graphs are usually represented as a list of the underlying geometric objects. As long as we can test whether two objects intersect in constant time, we can apply any graph algorithm to an intersection graph by pretending that the input graph is stored explicitly as an adjacency matrix.

• Any data structure composed from records with pointers between them can be seen as a directed graph. Graph algorithms can be applied to these data structures by pretending that the graph is stored in a standard adjacency list.

• Similarly, we can apply any graph algorithm to a configuration graph as though it were represented as a standard adjacency list, provided we can enumerate all possible moves from a given configuration in constant time each.

For the last two examples, we can enumerate the edges leaving any vertex in time proportional to its degree, but we cannot necessarily determine in constant time if two vertices are adjacent. (Is there a pointer from this record to that record? Can we get from this configuration to that configuration in one move?) Moreover, we usually don’t have the luxury of reorganizing the pointers in each record or the moves out of a given configuration into a more efficient data structure. Thus, a standard adjacency list, with neighbors stored in linked lists, is the appropriate model data structure.

In the rest of this book, unless explicitly stated otherwise, all time bounds for graph algorithms assume that the input graph is represented by a standard adjacency list. Similarly, unless explicitly stated otherwise, when an exercise asks you to design and analyze a graph algorithm, you should assume that the input graph is represented in a standard adjacency list.

## 5.5 Whatever-First Search
<!-- passage erickson-5.5 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=13 -->

So far we have only discussed local operations on graphs; arguably the most fundamental global question we can ask about graphs is reachability. Given a graph G and a vertex s in G, the reachability question asks which vertices are reachable from s; that is, for which vertices v is there a path from s to v? For now, let’s consider only undirected graphs; I’ll consider directed graphs briefly at the end of this section. For undirected graphs, the vertices reachable from s are precisely the vertices in the same component as s.

Perhaps the most natural reachability algorithm—at least for people like us who are used to thinking recursively—is depth-first search. This algorithm can be written either recursively or iteratively. It’s exactly the same algorithm either way; the only difference is that we can actually see the “recursion” stack in the non-recursive version.

```
RecursiveDFS(v):
    if v is unmarked
        mark v
        for each edge vw
            RecursiveDFS(w)
```

```
IterativeDFS(s):
    Push(s)
    while the stack is not empty
        v ← Pop
        if v is unmarked
            mark v
            for each edge vw
                Push(w)
```

Depth-first search is just one (perhaps the most common) species of a general family of graph traversal algorithms that I call whatever-first search. The generic traversal algorithm stores a set of candidate edges in some data structure that I’ll call a “bag”. The only important properties of a “bag” are that we can put stuff into it and then later take stuff back out. A stack is a particular type of bag, but certainly not the only one. Here is the generic algorithm:

```
WhateverFirstSearch(s):
    put s into the bag
    while the bag is not empty
        take v from the bag
        if v is unmarked
            mark v
            for each edge vw
                put w into the bag
```

I claim that WhateverFirstSearch marks every node reachable from s and nothing else. The algorithm clearly marks each vertex in G at most once. To show that it visits every node in a connected graph at least once, we modify the algorithm slightly; the modifications are in bold red. Instead of keeping vertices in the bag, the modified algorithm stores pairs of vertices. This modification allows us to remember, whenever we visit a vertex v for the first time, which previously-visited neighbor vertex put v into the bag. We call this earlier vertex the parent of v.

```
WhateverFirstSearch(s):
    put (∅, s) in bag
    while the bag is not empty
        take (p, v) from the bag
        if v is unmarked
            mark v
            parent(v) ← p
            for each edge vw
                put (v, w) into the bag
```

```
(⋆)
(†)
(⋆⋆)
```

Lemma 5.1. WhateverFirstSearch(s) marks every vertex reachable from s and only those vertices. Moreover, the set of all pairs (v, parent(v)) with parent(v) ≠ ∅ defines a spanning tree of the component containing s.

Proof: First we argue that the algorithm marks every vertex v that is reachable from s, by induction on the shortest-path distance from s to v. The algorithm marks s. Let v be any other vertex reachable from s, and let s→...→u→v be any path from s to v with the minimum number of edges. (There must be such a path, because v is reachable from s.) The prefix path s→...→u is shorter than the shortest path from s to u, so the inductive hypothesis implies that the algorithm marks u. When the algorithm marks u, it must immediately put the pair (u, v) into the bag, so it must later take (u, v) out of the bag, at which point the algorithm immediately marks v, unless it was already marked.

Every pair (v, parent(v)) with parent(v) ≠ ∅ is actually an edge in the underlying graph G. We claim that for any marked vertex v, the path of parent edges v→parent(v)→parent(parent(v))→... eventually leads back to s; we prove this claim by induction on the order in which vertices are marked. Trivially s is reachable from s, so let v be any other marked vertex. The parent of v must be marked before v is marked, so the inductive hypothesis implies that the parent path parent(v)→parent(parent(v))→... leads to s; adding one more parent edge s→parent(s) establishes the claim.

The previous claim implies that every vertex marked by the algorithm is reachable from s, and that the set of all parent edges forms a connected graph. Because every marked node except s has a unique parent, the number of parent edges is exactly one less than the number of marked vertices. We conclude that the parent edges form a tree. □

Analysis

The running time of the traversal algorithm depends on what data structure we use for the “bag”, but we can make a few general observations. Let T is the time required to insert a single item into the bag or delete a single item from the bag. The for loop (†) is executed exactly once for each marked vertex, and therefore at most V times. Each edge uv in the component of s is put into the bag exactly twice; once as the pair (u, v) and once as the pair (v, u), so line (⋆⋆) is executed at most 2E times. Finally, we can’t take more things out of the bag than we put in, so line (⋆) is executed at most 2E + 1 times. Thus, assuming the underlying graph G is stored in a standard adjacency list, WhateverFirstSearch runs in O(V + ET) time. (If G is stored in an adjacency matrix, the running time of WhateverFirstSearch increases to O(V^2 + ET).)

## 5.6 Important Variants
<!-- passage erickson-5.6 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=15 -->

Stack: Depth-First

If we implement the “bag” using a stack, we recover our original depth-first search algorithm. Stacks support insertions (push) and deletions (pop) in O(1) time each, so the algorithm runs in O(V + E) time. The spanning tree formed by the parent edges is called a depth-first spanning tree. The exact shape of the tree depends on the start vertex and on the order that neighbors are visited inside the for loop (†), but in general, depth-first spanning trees are long and skinny. We will consider several important properties and applications of depth-first search in Chapter 6.

Queue: Breadth-First

If we implement the “bag” using a queue, we get a different graph-traversal algorithm called breadth-first search. Queues support insertions (push) and deletions (pull) in O(1) time each, so the algorithm runs in O(V + E) time. In this case, the breadth-first spanning tree formed by the parent edges contains shortest paths from the start vertex s to every other vertex in its component; we will consider shortest paths in detail in Chapter 8. Again, the exact shape of a breadth-first spanning tree depends on the start vertex and on the order that neighbors are visited in the for loop (†), but in general, breadth-first spanning trees are short and bushy.

Figure 5.12. A depth-first spanning tree and a breadth-first spanning tree of the same graph, both starting at the center vertex.

Priority Queue: Best-First

Finally, if we implement the “bag” using a priority queue, we get yet another family of algorithms called best-first search. Because the priority queue stores at most one copy of each edge, inserting an edge or extracting the minimumpriority edge requires O(log E) time, which implies that best-first search runs in O(V + E log E) time.

I describe best-first search as a “family of algorithms”, rather than a single algorithm, because there are different methods to assign priorities to the edges, and these choices lead to different algorithmic behavior. I’ll describe three well-known variants below, but there are many others. In all three examples, we assume that every edge uv or u→v in the input graph has a non-negative weight w(uv) or w(u→v).

First, if the input graph is undirected and we use the weight of each edge as its priority, best-first search constructs the minimum spanning tree of the component of s. Surprisingly, as long as all the edge weights are distinct, the resulting tree does not depend on the start vertex or the order that neighbors are visited; in this case, the minimum spanning tree is actually unique. This instantiation of best-first search is commonly (but, as usual, incorrectly) known as Prim’s algorithm; we’ll discuss this and other minimum-spanning-trees in more detail in Chapter 7.

Define the length of a path to be the sum of the weights of its edges. We can also compute shortest paths in weighted graphs using best-first search, as follows. Every marked vertex v stores a distance dist(v). Initially we set dist(s) = 0. For every other vertex v, when we set parent(v) ← p, we also set dist(v) ← dist(p) + w(p→v), and when we insert the edge v→w into the priority queue, we use the priority dist(v) + w(v→w). Assuming all edge weights are positive, dist(v) is the length of the shortest path from s to v. This instantiation of best-first search is commonly (but, as usual, strictly speaking, incorrectly) known as Dijkstra’s algorithm; we’ll see this algorithm again in Chapter 8.

Finally, define the width of a path to be the minimum weight of any edge in the path. A simple modification of “Dijkstra’s” best-first search algorithm computes widest paths from s to every other reachable vertex; widest paths are also called bottleneck shortest paths. Every marked vertex v stores a value width(v). Initially we set width(s) = ∞. For every other vertex v, when we set parent(v) ← p, we also set width(v) ← min{width(p), w(p→v)}, and when we insert the edge v→w into the priority queue, we use the priority min{width(v), w(v→w)}. Widest paths are useful in algorithms for computing maximum flows, which (you guessed it) we’ll consider in Chapter 10.

## 5.6 Important Variants (part 2)
<!-- passage erickson-5.6-2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=17 -->

Disconnected Graphs

WhateverFirstSearch(s) only visits the vertices reachable from a single start vertex s. To visit every vertex in G, we can use the following simple “wrapper” function.

```
WFSAll(G):
    for all vertices v
        unmark v
    for all vertices v
        if v is unmarked
            WhateverFirstSearch(v)
```

Wait, I hear you ask, why are you making this so complicated? Why not just scan the vertex array?

```
MarkEveryVertexDuh(G):
    for all vertices v
        mark v
```

Well, sure, if you have an complete list of vertices, then you can do that, but remember that not all graphs are represented so explicitly. More importantly, even if we do have an explicit vertex list, the order in which this naive algorithm visits vertices is determined by their order in the data structure, not by the abstract structure of the graph.

In particular, unlike a naive scan through the vertices, WFSAll visits all the vertices in one component, and then all the vertices in the next component, and so on through each component of the input graph. This component-bycomponent traversal allows us, for example, to count the components of a disconnected graph using a single counter.

```
CountComponents(G):
    count ← 0
    for all vertices v
        unmark v
    for all vertices v
        if v is unmarked
            count ← count + 1
            WhateverFirstSearch(v)
    return count
```

With just a bit more work, we can record which component contains each vertex, instead of merely marking it.

```
CountAndLabel(G):
    count ← 0
    for all vertices v
        unmark v
    for all vertices v
        if v is unmarked
            count ← count + 1
            LabelOne(v, count)
    return count
```

```
⟨⟨Label one component⟩⟩
```

```
LabelOne(v, count):
    while the bag is not empty
        take v from the bag
        if v is unmarked
            mark v
            comp(v) ← count
            for each edge vw
                put w into the bag
```

WFSAll marks every vertex once, puts every edge into the bag once, and takes every edge out of the bag once, so the overall running time is O(V + ET), where T is the time for a bag operation. In particular, if we run depth-first search or breadth-first search at every vertex, the resulting algorithm still requires only O(V + E) time.

Moreover, because WhateverFirstSearch computes a spanning tree of one component, we can use WFSAll to compute a spanning forest of the entire graph. In particular, best-first search with edge weights as priorities computes the minimum-weight spanning forest in O(V + E log E).

Shockingly, at least one extremely popular algorithms textbook claims that this wrapper can only be used with depth-first search. This claim is flatly incorrect. In fact, the very first implementation of breadth-first search, written around 1945 by Konrad Zuse in his proto-language Plankalkül, was developed for the specific purpose of counting and labeling the components of an undirected graph.

Directed Graphs

Whatever-first search is easy to adapt to directed graphs; the only difference is that when we mark a vertex, we put all of its out-neighbors into the bag. In fact, if we are using standard adjacency lists or adjacency matrices, we do not have to change the code at all!

```
WhateverFirstSearch(s):
    put s into the bag
    while the bag is not empty
        take v from the bag
        if v is unmarked
            mark v
            for each edge v→w
                put w into the bag
```

Our earlier proof implies that the algorithm marks every vertex reachable from s, and the directed edges parent(v)→p define a rooted tree, with all edges directed away from the root s. However, even if the graph is connected, we no longer necessarily obtain a spanning tree of the graph, because reachability is no longer symmetric.

On the gripping hand, WhateverFirstSearch does define a spanning tree of the vertices reachable from s. Moreover, by varying the instantiation of the “bag”, we can obtain a depth-first spanning tree, a breadth-first spanning tree, a minimum-weight directed spanning tree, a shortest-path tree, or a widest-path tree of those reachable vertices.

## 5.7 Graph Reductions: Flood Fill
<!-- passage erickson-5.7 https://jeffe.cs.illinois.edu/teaching/algorithms/book/05-graphs.pdf#page=19 -->

One of the earliest modern examples of whatever-first search was proposed by Edward Moore in the mid-1950s. A pixel map is a two-dimensional array whose value represent colors; the individual entries in the array are called pixels, an abbreviation of picture elements. A connected region in a pixel map is a connected subset of pixels that all have the same color, where two pixels are considered adjacent if they are immediate horizontal or vertical neighbors. The flood fill operation, commonly represented by a paint can in raster-graphics editing software, changes every pixel in a connected region to a new color; the input to the operation consists of the indices i and j of one pixel in the target region and the new color.

Figure 5.13. An example of flood fill

The flood-fill problem can be reduced to the reachability problem by chasing the definitions. We define an undirected graph G = (V, E), whose vertices are the individual pixels, and whose edges connect neighboring pixels with the same color. Each connected region in the pixel map is a component of G; thus, the flood-fill problem reduces to a reachability problem in G. We can solve this reachability problem using whatever-first search in G, starting at the given pixel (i, j), with one minor modification; whenever we mark a vertex, we immediately change its color. For an n × n pixel map, the graph G has n^2 vertices and at most 2n^2 edges, so whatever-first search runs in O(V + E) = O(n^2) time.

This simple example demonstrates the essential ingredients of a reduction. Rather than solving the flood-fill problem from scratch, we use an existing algorithm as a black-box subroutine. How whatever-first search works is utterly irrelevant here; all that matters is its specification: Given a graph G and a starting vertex s, mark every vertex in G that is reachable from s. Like any other subroutine, we still have to describe how to construct the input and how to use its output. We also have to analyze our resulting algorithm in terms of our input parameters, not the vertices and edges of whatever intermediate graph our algorithm constructs.

Now that we have an algorithm that works—but only now—we can apply two easy optimizations to make it faster, one practical and the other theoretical: • In an actual implementation, we would not actually build a separate graph data structure for G. Instead, we can use the pixel map directly as though it were a standard adjacency list, because we can list the same-color neighbors of any pixel in O(1) time each. In particular, there is no need to separately “mark” vertices; we can use the color of the pixels instead.

• More careful analysis implies that the running time is proportional to the number of pixels in the region being filled—equivalently, the number of vertices in component of G containing vertex (i, j)—which could be considerably smaller than O(n^2).
