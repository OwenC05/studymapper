# 6. Depth-First Search

From *Algorithms* by Jeff Erickson (https://jeffe.cs.illinois.edu/teaching/algorithms/), CC BY 4.0. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.

## 6 Depth-First Search (chapter introduction)
<!-- passage erickson-6 https://jeffe.cs.illinois.edu/teaching/algorithms/book/06-dfs.pdf#page=1 -->

In the previous chapter, we considered a generic algorithm—whatever-first search—for traversing arbitrary graphs, both undirected and directed. In this chapter, we focus on a particular instantiation of this algorithm called depth-first search, and primarily on the behavior of this algorithm in directed graphs.

Although depth-first search can be accurately described as “whatever-first search with a stack”, the algorithm is normally implemented recursively, rather than using an explicit stack:

```
DFS(v):
    if v is unmarked
        mark v
        for each edge v→w
            DFS(w)
```

We can make this algorithm slightly faster (in practice) by checking whether a node is marked before we recursively explore it. This modification ensures that we call DFS(v) only once for each vertex v. We can further modify the algorithm to compute other useful information about the vertices and edges, by introducing two black-box subroutines, PreVisit and PostVisit, which we leave unspecified for now.

```
DFS(v):
    mark v
    PreVisit(v)
    for each edge vw
        if w is unmarked
            parent(w) ← v
            DFS(w)
    PostVisit(v)
```

Recall that a node w is reachable from another node v in a directed graph G— or more simply, v can reach w—if and only if G contains a directed path from v to w. Let reach(v) denote the set of vertices reachable from v (including v itself). If we unmark all vertices in G, and then call DFS(v), the set of marked vertices is precisely reach(v).

Reachability in undirected graphs is symmetric: v can reach w if and only if w can reach v. As a result, after unmarking all vertices of an undirected graph G, calling DFS(v) traverses the entire component of v, and the parent pointers define a spanning tree of that component.

The situation is more subtle with directed graphs, as shown in the figure below. Even though the graph is “connected”, different vertices can reach different, and potentially overlapping, portions of the graph. The parent pointers assigned by DFS(v) define a tree rooted at v whose vertices are precisely reach(v), but this is not necessarily a spanning tree of the graph.

Figure 6.1. Depth-first trees rooted at different vertices in the same directed graph.

As usual, we can extend our reachability algorithm to traverse the entire input graph, even if it is disconnected, using the standard wrapper function shown on the left in Figure 6.2. Here we add a generic black-box subroutine Preprocess to perform any necessary preprocessing for the PreVisit and PostVisit functions.

```
DFSAll(G):
    Preprocess(G)
    for all vertices v
        unmark v
    for all vertices v
        if v is unmarked
            DFS(v)
```

```
DFSAll(G):
    Preprocess(G)
    add vertex s
    for all vertices v
        add edge s→v
        unmark v
    DFS(s)
```

Figure 6.2. Two formulations of the standard wrapper algorithm for depth-first search

Alternatively, if we are allowed to modify the graph, we can add a new source vertex s, with edges to every other vertex in G, and then make a single call to DFS(s), as shown on the right of Figure 6.2. Now the resulting parent pointers always define a spanning tree of the augmented input graph, but not of the original input graph. Otherwise, the two wrapper functions have essentially identical behavior; choosing one or the other is entirely a matter of convenience.

Again, this algorithm behaves slightly differently for undirected and directed graphs. In undirected graphs, as we saw in the previous chapter, it is easy to adapt DFSAll to count the components of a graph; in particular, the parent pointers computed by DFSAll define a spanning forest of the input graph, containing a spanning tree for each component. When the graph is directed, however, DFSAll may discover any number of “components” between 1 and V, even when the graph is “connected”, depending on the precise structure of the graph and the order in which the wrapper algorithm visits the vertices.

## 6.1 Preorder and Postorder
<!-- passage erickson-6.1 https://jeffe.cs.illinois.edu/teaching/algorithms/book/06-dfs.pdf#page=3 -->

Hopefully you are already familiar with preorder and postorder traversals of rooted trees, both of which can be computed using depth-first search. Similar traversal orders can be defined for arbitrary directed graphs—even if they are disconnected—by passing around a counter, as shown in Figure 6.3. Equivalently, we can use our generic depth-first-search algorithm with the following subroutines Preprocess, PreVisit, and PostVisit.

```
Preprocess(G):
    clock ← 0
```

```
PreVisit(v):
    clock ← clock + 1
    v.pre ← clock
```

```
PostVisit(v):
    clock ← clock + 1
    v.post ← clock
```

```
DFSAll(G):
    clock ← 0
    for all vertices v
        unmark v
    for all vertices v
        if v is unmarked
            clock ← DFS(v, clock)
```

```
DFS(v, clock):
    mark v
    clock ← clock + 1; v.pre ← clock
    for each edge v→w
        if w is unmarked
            w.parent ← v
            clock ← DFS(w, clock)
    clock ← clock + 1; v.post ← clock
    return clock
```

Figure 6.3. Defining preorder and postorder via depth-first search.

In either formulation, this algorithm assigns assigns v.pre (and advances the clock) just after pushing v onto the recursion stack, and it assigns v.post (and advances the clock) just before popping v off the recursion stack. It follows that for any two vertices u and v, the intervals [u.pre, u.post] and [v.pre, v.post] are either disjoint or nested. Moreover, [u.pre, u.post] contains [v.pre, v.post] if and only if DFS(v) is called during the execution of DFS(u), or equivalently, if and only if u is an ancestor of v in the final forest of parent pointers.

After DFSAll labels every node in the graph, the labels v.pre define a preordering of the vertices, and the labels v.post define a postordering of the vertices. With a few trivial exceptions, every graph has several different preand postorderings, depending on the order that DFS considers edges leaving each vertex, and the order that DFSAll considers vertices.

For the rest of this chapter, we refer to v.pre as the starting time of v (or less formally, “when v starts”), v.post as the finishing time of v (or less formally, “when v finishes”), and the interval between the starting and finishing times as the active interval of v (or less formally, “while v is active”).

Classifying Vertices and Edges

During the execution of DFSAll, each vertex v of the input graph has one of three states:

• new if DFS(v) has not been called, that is, if clock < v.pre;

• active if DFS(v) has been called but has not returned, that is, if v.pre ≤ clock < v.post;

• finished if DFS(v) has returned, that is, if v.post ≤ clock.

Because starting and finishing times correspond to pushes and pops on the recursion stack, a vertex is active if and only if it is on the recursion stack. It follows that the active nodes always comprise a directed path in G.

Figure 6.4. A depth-first forest of a directed graph, and the corresponding active intervals of its vertices, defining the preordering abfgchdlokpeinjm and the postordering dkoplhcgfbamjnie. Forest edges are solid; dashed edges are explained in Figure 6.5.

The edges of the input graph fall into four different classes, depending on how their active intervals intersect. Fix your favorite edge u→v.

• If v is new when DFS(u) begins, then DFS(v) must be called during the execution of DFS(u), either directly or through some intermediate recursive calls. In either case, u is a proper ancestor of v in the depth-first forest, and u.pre < v.pre < v.post < u.post.

– If DFS(u) calls DFS(v) directly, then u = v.parent and u→v is called a tree edge.

– Otherwise, u→v is called a forward edge.

• If v is active when DFS(u) begins, then v is already on the recursion stack, which implies the opposite nesting order v.pre < u.pre < u.post < v.post. Moreover, G must contain a directed path from v to u. Edges satisfying this condition are called back edges.

• If v is finished when DFS(u) begins, we immediately have v.post < u.pre. Edges satisfying this condition are called cross edges.

• Finally, the fourth ordering u.post < v.pre is impossible.

These edge classes are illustrated in Figure 6.5. Again, the actual classification of edges depends on the order in which DFSAll considers vertices and the order in which DFS considers the edges leaving each vertex.

Figure 6.5. Classification of edges by depth-first search.

Finally, the following key lemma characterizes ancestors and descendants in any depth-first forest according to vertex states during the traversal.

Lemma 6.1. Fix an arbitrary depth-first traversal of any directed graph G. The following statements are equivalent for all vertices u and v of G.

(a) u is an ancestor of v in the depth-first forest.

(b) u.pre ≤ v.pre < v.post ≤ u.post.

(c) Just after DFS(v) is called, u is active.

(d) Just before DFS(u) is called, there is a path from u to v in which every vertex (including u and v) is new.

Proof: First, suppose u is an ancestor of v in the depth-first forest. Then by definition there is a path P of tree edges u to v. By induction on the path length, we have u.pre ≤ w.pre < w.post ≤ u.post for every vertex w in P, and thus every vertex in P is new before DFS(u) is called. In particular, we have u.pre ≤ v.pre < v.post ≤ u.post, which implies that u is active while DFS(v) is executing.

Because parent pointers correspond to recursive calls, u.pre ≤ v.pre < v.post ≤ u.post implies that u is an ancestor of v.

Suppose u is active just after DFS(v) is called. Then u.pre ≤ v.pre < v.post ≤ u.post, which implies that there is a path of (zero or more) tree edges from u, through the intermediate nodes on the recursion stack (if any), to v.

Finally, suppose u is not an ancestor of v. Fix an arbitrary path P from u to v, let x be the first vertex in P that is not a descendant of u, and let w be the predecessor of x in P. The edge w→x guarantees that x.pre < w.post, and w.post < u.post because w is a descendant of u, so x.pre < u.post. It follows that x.pre < u.pre, because otherwise x would be a descendant of u. Because active intervals are properly nested, there are only two possibilities:

• If u.post < x.post, then x is active when DFS(u) is called.

• If x.post < u.pre, then x is already finished when DFS(u) is called.

We conclude that every path from u to v contains a vertex that is not new when DFS(u) is called. □

## 6.2 Detecting Cycles
<!-- passage erickson-6.2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/06-dfs.pdf#page=7 -->

A directed acyclic graph or dag is a directed graph with no directed cycles. Any vertex in a dag that has no incoming vertices is called a source; any vertex with no outgoing edges is called a sink. An isolated vertex with no incident edges at all is both a source and a sink. Every dag has at least one source and one sink, but may have more than one of each. For example, in the graph with n vertices but no edges, every vertex is a source and every vertex is a sink.

Figure 6.6. A directed acyclic graph. Vertices e, f, and j are sources; vertices b, c, and p are sinks.

Recall from our earlier case analysis that if u.post < v.post for any edge u→v, the graph contains a directed path from v to u, and therefore contains a directed cycle through the edge u→v. Thus, we can determine whether a given directed graph G is a dag in O(V + E) time by computing a postordering of the vertices and then checking each edge by brute force.

Alternatively, instead of numbering the vertices, we can explicitly maintain the status of each vertex and immediately return False if we ever discover an edge to an active vertex. This algorithm also runs in O(V + E) time; see Figure 6.7.

Figure 6.7. A linear-time algorithm to determine if a graph is acyclic.

## 6.3 Topological Sort
<!-- passage erickson-6.3 https://jeffe.cs.illinois.edu/teaching/algorithms/book/06-dfs.pdf#page=8 -->

A topological ordering of a directed graph G is a total order ≺ on the vertices such that u ≺ v for every edge u→v. Less formally, a topological ordering arranges the vertices along a horizontal line so that all edges point from left to right. A topological ordering is clearly impossible if the graph G has a directed cycle—the rightmost vertex of the cycle would have an edge pointing to the left!

On the other hand, consider an arbitrary postordering of an arbitrary directed graph G. Our earlier analysis implies that u.post < v.post for any edge u→v, then G contains a directed path from v to u, and therefore contains a directed cycle through u→v. Equivalently, if G is acyclic, then u.post > v.post for every edge u→v. It follows that every directed acyclic graph G has a topological ordering; in particular, the reversal of any postordering of G is a topological ordering of G.

Figure 6.8. Reversed postordering of the dag from Figure 6.6.

If we require the topological ordering in a separate data structure, we can simply write the vertices into an array in reverse postorder, in O(V + E) time, as shown in Figure 6.9.

Implicit Topological Sort

But recording the topological order into a separate data structure is usually overkill. In most applications of topological sort, the ordered list of the vertices is not our actual goal; rather, we want to perform some fixed computation at each vertex of the graph, either in topological order or in reverse topological order. For these applications, it is not necessary to record the topological order at all!

Figure 6.9. Explicit topological sort

If we want to process a directed acyclic graph in reverse topological order, it suffices to process each vertex at the end of its recursive depth-first search. After all, topological order is the same as reversed postorder!

```
PostProcess(G):
    for all vertices v
        v.status ← New
    for all vertices v
        if v is unmarked
            PostProcessDFS(v)
```

```
PostProcessDFS(v):
    v.status ← Active
    for each edge v→w
        if w.status = New
            PostProcessDFS(w)
        else if w.status = Active
            fail gracefully
    v.status ← Finished
    Process(v)
```

If we already know that the input graph is acyclic, we can further simplify the algorithm by simply marking vertices instead of recording their search status.

```
PostProcessDag(G):
    for all vertices v
        unmark v
    for all vertices v
        if v is unmarked
            PostProcessDagDFS(s)
```

```
PostProcessDagDFS(v):
    mark v
    for each edge v→w
        if w is unmarked
            PostProcessDagDFS(w)
    Process(v)
```

This is just the standard depth-first search algorithm, with PostVisit renamed to Process!

Because it is such a common operation on directed acyclic graphs, I sometimes express postorder processing of a dag idiomatically as follows:

```
PostProcessDag(G):
    for all vertices v in postorder
        Process(v)
```

For example, our earlier explicit topological sort algorithm can be written as follows:

```
TopologicalSort(G):
    clock ← V
    for all vertices v in postorder
        S[clock] ← v
        clock ← clock − 1
    return S[1.. V]
```

To process a dag in forward topological order, we can record a topological ordering of the vertices into an array and then run a simple for-loop. Alternatively, we can apply depth-first search to the reversal of G, denoted rev(G), obtained by replacing each each v→w with its reversal w→v. Reversing a directed cycle gives us another directed cycle with the opposite orientation, so the reversal of a dag is another dag. Every source in G is a sink in rev(G) and vice versa; it follows inductively that every topological ordering of rev(G) is the reversal of a topological ordering of G. The reversal of any directed graph (represented in a standard adjacency list) can be computed in O(V + E) time; the details of this construction are left as an easy exercise.

## 6.5 Strong Connectivity
<!-- passage erickson-6.5 https://jeffe.cs.illinois.edu/teaching/algorithms/book/06-dfs.pdf#page=13 -->

Let’s go back to the proper definition of connectivity in directed graphs. Recall that one vertex u can reach another vertex v in a directed graph G if G contains a directed path from u to v, and that reach(u) denotes the set of all vertices that u can reach. Two vertices u and v are strongly connected if u can reach v and v can reach u. A directed graph is strongly connected if and only if every pair of vertices is strongly connected.

Tedious definition-chasing implies that strong connectivity is an equivalence relation over the set of vertices of any directed graph, just like connectivity in undirected graphs. The equivalence classes of this relation are called the strongly connected components—or more simply, the strong components—of G. Equivalently, a strong component of G is a maximal strongly connected subgraph of G. A directed graph G is strongly connected if and only if G has exactly one strong component; at the other extreme, G is a dag if and only if every strong component of G consists of a single vertex.

The strong component graph scc(G) is another directed graph obtained from G by contracting each strong component to a single vertex and collapsing parallel edges. (The strong component graph is sometimes also called the meta-graph or condensation of G.) It’s not hard to prove (hint, hint) that scc(G) is always a dag. Thus, at least in principle, it is possible to topologically order the strong components of G; that is, the vertices can be ordered so that every back edge joins two edges in the same strong component.

Figure 6.13. The strong components of a graph G and the strong component graph scc(G).

It is straightforward to compute the strong component of a single vertex v in O(V + E) time. First we compute reach(v) via whatever-first search. Then we compute reach^{−1}(v) = {u ♣ v ∈ reach(u)} by searching the reversal of G. Finally, the strong component of v is the intersection reach(v) ∩ reach^{−1}(v). In particular, we can determine whether the entire graph is strongly connected in O(V + E) time.

Similarly, we can compute all the strong components in a directed graph by combining the previous algorithm with our standard wrapper function. However, the resulting algorithm runs in O(V E) time; there are at most V strong components, and each requires O(E) time to discover, even when the graph is a dag. Surely we can do better! After all, we only need O(V + E) time to decide whether every strong component is a single vertex.

## 6.6 Strong Components in Linear Time
<!-- passage erickson-6.6 https://jeffe.cs.illinois.edu/teaching/algorithms/book/06-dfs.pdf#page=14 -->

In fact, there are several algorithms to compute strong components in O(V + E) time, all of which rely on the following observation.

Lemma 6.2. Fix a depth-first traversal of any directed graph G. Each strong component C of G contains exactly one node that does not have a parent in C. (Either this node has a parent in another strong component, or it has no parent.)

Proof: Let C be an arbitrary strong component of G. Consider any path from one vertex v ∈ C to another vertex w ∈ C. Every vertex on this path can reach w, and thus can reach every vertex in C; symmetrically, every node on this path can be reached by v, and thus can be reached by every vertex in C. We conclude that every vertex on this path is also in C.

Let v be the vertex in C with the earliest starting time. If v has a parent, then parent(v) starts before v and thus cannot be in C.

Now let w be another vertex in C. Just before DFS(v) is called, every vertex in C is new, so there is a path of new vertices from v to w. Lemma 6.1 now implies that w is a descendant of v in the depth-first forest. Every vertex on the path of tree edges v to w lies in C; in particular, parent(w) ∈ C. □

The previous lemma implies that each strong component of a directed graph G defines a connected subtree of any depth-first forest of G. In particular, for any strong component C, the vertex in C with the earliest starting time is the lowest common ancestor of all vertices in C; we call this vertex the root of C.

Figure 6.14. Strong components are contiguous in the depth-first forest.

I’ll present two algorithms, both of which follow the same intuitive outline. Let C be any strong component of G that is a sink in scc(G); we call C a sink component. Equivalently, C is a sink component if the reach of any vertex in C is precisely C. We can find all the strong components in G by repeatedly finding a vertex v in some sink component (somehow), finding the vertices reachable from v, and removing that sink component from the input graph, until no vertices remain. This isn’t quite an algorithm yet, because it’s not clear how to find a vertex in a sink component!

```
StrongComponents(G):
    count ← 0
    while G is non-empty
        C ← ∅
        count ← count + 1
        v ← any vertex in a sink component of G ⟨⟨Magic!⟩⟩
        for all vertices w in reach(v)
            w.label ← count
            add w to C
        remove C and its incoming edges from G
```

Figure 6.15. Almost an algorithm to compute strong components.

Kosaraju and Sharir’s Algorithm

At first glance, finding a vertex in a sink component quickly seems quite difficult. However, it’s actually quite easy to find a vertex in a source component—a strong component of G that corresponds to a source in scc(G)—using depth-first search.

Lemma 6.3. The last vertex in any postordering of G lies in a source component of G.

Proof: Fix a depth-first traversal of G, and let v be the last vertex in the resulting postordering. Then DFS(v) must be the last direct call to DFS made by the wrapper algorithm DFSAll. Moreover, v is the root of one of the trees in the depth-first forest, so any node x with x.post > v.pre is a descendant of v. Finally, v is the root of its strong component C.

For the sake of argument, suppose there is an edge x→y such that x ∉ C and y ∈ C. Then x can reach y, and y can reach v, so x can reach v. Because v is the root of C, vertex y is a descendant of v, and thus v.pre < y.pre. The edge x→y guarantees that y.pre < x.post and therefore v.pre < x.post. It follows that x is a descendant of v. But then v can reach x (through tree edges), contradicting our assumption that x ∉ C. □

It is easy to check (hint, hint) that rev(scc(G)) = scc(rev(G)) for any directed graph G. Thus, the last vertex in a postordering of rev(G) lies in a sink component of the original graph G. Thus, if we traverse the graph a second time, where the wrapper function follows a reverse postordering of rev(G), then each call to DFS visits exactly one strong component of G.

Putting everything together, we obtain the algorithm shown in Figure 6.16, which counts and labels the strong components of any directed graph in O(V +E) time. This algorithm was discovered (but never published) by Rao Kosaraju in 1978, and later independently rediscovered by Micha Sharir in 1981. The Kosaraju-Sharir algorithm has two phases. The first phase performs a depth-first search of rev(G), pushing each vertex onto a stack when it is finished. In the second phase, we perform a whatever-first traversal of the original graph G, considering vertices in the order they appear on the stack. The algorithm labels each vertex with the root of its strong component (with respect to the second depth-first traversal).

Figure 6.17 shows the Kosaraju-Sharir algorithm running on our example graph. With only minor modifications to the algorithm, we can also compute the strong component graph scc(G) in O(V + E) time.

```
KosarajuSharir(G):
    S ← new empty stack
    for all vertices v
        unmark v
        v.root ← None
    ⟨⟨Phase 1: Push in postorder in rev(G)⟩⟩
    for all vertices v
        if v is unmarked
            PushPostRevDFS(v, S)
    ⟨⟨Phase 2: DFS again in stack order⟩⟩
    while S is non-empty
        v ← Pop(S)
        if v.root = None
            LabelOneDFS(v, v)
```

```
PushPostRevDFS(v, S):
    mark v
    for each edge u→v ⟨⟨Reversed!⟩⟩
        if u is unmarked
            PushPostRevDFS(u, S)
    Push(v, S)
```

```
LabelOneDFS(v, r):
    v.root ← r
    for each edge v→w
        if w.root = None
            LabelOneDFS(w, r)
```

Figure 6.16. The Kosaraju-Sharir strong components algorithm

## 6.6 Strong Components in Linear Time (part 2)
<!-- passage erickson-6.6-2 https://jeffe.cs.illinois.edu/teaching/algorithms/book/06-dfs.pdf#page=17 -->

Figure 6.17. The Kosaraju-Sharir algorithm in action. Top: Depth-first traversal of the reversed graph. Bottom: Depth-first traversal of the original graph, visiting root vertices in reversed postorder from the first traversal.

Tarjan’s Algorithm

An earlier but considerably more subtle linear-time algorithm to compute strong components was published by Bob Tarjan in 1972. Intuitively, Tarjan’s algorithm identifies a source component of G, “deletes” it, and then “recursively” finds the remaining strong components; however, the entire computation happens during a single depth-first search.

Fix an arbitrary depth-first traversal of some directed graph G. For each vertex v, let low(v) denote the smallest starting time among all vertices reachable from v by a path of tree edges followed by at most one non-tree edge. Trivially, low(v) ≤ v.pre, because v can reach itself through zero tree edges followed by zero non-tree edges. Tarjan observed that sink components can be characterized in terms of this low function.

Lemma 6.4. A vertex v is the root of a sink component of G if and only if low(v) = v.pre and low(w) < w.pre for every proper descendant w of v.

Proof: First, let v be a vertex such that low(v) = v.pre. Then there is no edge w→x where w is a descendant of v and x.pre < v.pre. On the other hand, v cannot reach any vertex y such that y.pre > v.post. It follows that v can reach only its descendants, and therefore any descendant of v can reach only descendants of v. In particular, v cannot reach its parent (if it has one), so v is the root of its strong component.

Now suppose in addition that low(w) < w.pre for every descendant w of v. Then each descendant w can reach another vertex x (which must be another descendant of v) such that x.pre < w.pre. Thus, by induction, every descendant of v can reach v. It follows that the descendants of v comprise the strong component C whose root is v. Moreover, C must be a sink component, because v cannot reach any vertex outside of C.

On the other hand, suppose v is the root of a sink component C. Then v can reach another vertex w if and only if w ∈ C. But v can reach all of its descendants, and every vertex in C is a descendant of v, so v’s descendants comprise C. If low(w) = w.pre for any other node w ∈ C, then w would be another root of C, which is impossible. □

Computing low(v) for every vertex v via depth-first search is straightforward; see Figure 6.18.

Lemma 6.4 implies that after running FindLow, we can identify the root of every sink component in O(V + E) time (by a global whatever-first search), and then mark and delete those sink components in O(V + E) additional time (by calling whatever-first search at each root), and then recurse. Unfortunately, the resulting algorithm might require V iterations, each removing only a single vertex, naively giving us a total running time of O(V E).

```
FindLow(G):
    clock ← 0
    for all vertices v
        unmark v
        for all vertices v
            if v is unmarked
                FindLowDFS(v)
```

```
FindLowDFS(v):
    mark v
    clock ← clock + 1
    v.pre ← clock
    v.low ← v.pre
    for each edge v→w
        if w is unmarked
            FindLowDFS(w)
            v.low ← min{v.low, w.low}
        else
            v.low ← min{v.low, w.pre}
```

Figure 6.18. Computing low(v) for every vertex v.

To speed up this strategy, Tarjan’s algorithm maintains an auxiliary stack of vertices (separate from the recursion stack). Whenever we start a new vertex v, we push it onto the stack. Whenever we finish a vertex v, we compare v.low with v.pre. Then the first time we discover that v.low = v.pre, we know three things:

• Vertex v is the root of a sink component C.

• All vertices in C appear consecutively at the top of the auxiliary stack.

• The deepest vertex in C on the auxiliary stack is v.

At this point, we can identify the vertices in C by popping them off the auxiliary stack one by one, stopping when we pop v.

We could delete the vertices in C and recursively compute the strong components of the remaining graph, but that would be wasteful, because we would repeat verbatim all computation done before visiting v. Instead, we label each vertex in C, identifying v as the root of its strong component, and then ignore labeled vertices for the rest of the depth-first search. Formally, this modification changes the definition of low(v) to the smallest starting time among all vertices in the same strong component as v that v can reach by a path of tree edges followed by at most one non-tree edge. But to prove correctness, it’s easier to observe that ignoring labeled vertices leads the algorithm to exactly the same behavior as actually deleting them.

Finally, Tarjan’s algorithm is shown in Figure 6.19, with the necessary modifications from FindLow (Figure 6.18) indicated in bold red. The running time of the algorithm can be split into two parts. Each vertex is pushed onto S once and popped off S once, so the total time spent maintaining the auxiliary stack (the red stuff) is O(V). If we ignore the auxiliary stack maintenance, the rest of the algorithm is just a standard depth-first search. We conclude that the algorithm runs in O(V + E) time.

```
Tarjan(G):
    clock ← 0
    S ← new empty stack
    for all vertices v
        unmark v
        v.root ← None
    for all vertices v
        if v is unmarked
            TarjanDFS(v)
```

```
TarjanDFS(v):
    mark v
    clock ← clock + 1
    v.pre ← clock
    v.low ← v.pre
    Push(S, v)
    for each edge v→w
        if w is unmarked
            TarjanDFS(w)
            v.low ← min{v.low, w.low}
        else if w.root = None
            v.low ← min{v.low, w.pre}
    if v.low = v.pre
        repeat
            w ← Pop(S)
            w.root ← v
        until w = v
```

Figure 6.19. Tarjan’s strong components algorithm.
