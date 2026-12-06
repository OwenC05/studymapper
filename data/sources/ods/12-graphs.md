# 12. Graphs

From *Open Data Structures (in pseudocode)* by Pat Morin (https://opendatastructures.org/ods-python/), CC BY 2.5 CA. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.

## 12 Graphs (chapter introduction)
<!-- passage ods-12 https://opendatastructures.org/ods-python/12_Graphs.html -->

In this chapter, we study two representations of graphs and basic algorithms that use these representations.

Mathematically, a (directed) graph is a pair G=(V,E) where V is a set of vertices and E is a set of ordered pairs of vertices called edges. An edge (i,j) is directed from i to j; i is called the source of the edge and j is called the target. A path in G is a sequence of vertices v_0,...,v_k such that, for every i∈{1,...,k}, the edge (v_{i-1},v_i) is in E. A path v_0,...,v_k is a cycle if, additionally, the edge (v_k,v_0) is in E. A path (or cycle) is simple if all of its vertices are unique. If there is a path from some vertex v_i to some vertex v_j then we say that v_j is reachable from v_i. An example of a graph is shown in Figure 12.1.

Figure 12.1: A graph with twelve vertices. Vertices are drawn as numbered circles and edges are drawn as pointed curves pointing from source to target.

Due to their ability to model so many phenomena, graphs have an enormous number of applications. There are many obvious examples. Computer networks can be modelled as graphs, with vertices corresponding to computers and edges corresponding to (directed) communication links between those computers. City streets can be modelled as graphs, with vertices representing intersections and edges representing streets joining consecutive intersections.

Less obvious examples occur as soon as we realize that graphs can model any pairwise relationships within a set. For example, in a university setting we might have a timetable conflict graph whose vertices represent courses offered in the university and in which the edge (i,j) is present if and only if there is at least one student that is taking both class i and class j. Thus, an edge indicates that the exam for class i should not be scheduled at the same time as the exam for class j.

Throughout this section, we will use n to denote the number of vertices of G and m to denote the number of edges of G. That is, n=|V| and m=|E|. Furthermore, we will assume that V={0,...,n-1}. Any other data that we would like to associate with the elements of V can be stored in an array of length n.

Some typical operations performed on graphs are:

- add_edge(i,j): Add the edge (i,j) to E.

- remove_edge(i,j): Remove the edge (i,j) from E.

- has_edge(i,j): Check if the edge (i,j)∈E

- out_edges(i): Return a List of all integers j such that (i,j)∈E

- in_edges(i): Return a List of all integers j such that (j,i)∈E

Note that these operations are not terribly difficult to implement efficiently. For example, the first three operations can be implemented directly by using a USet, so they can be implemented in constant expected time using the hash tables discussed in Chapter 5. The last two operations can be implemented in constant time by storing, for each vertex, a list of its adjacent vertices.

However, different applications of graphs have different performance requirements for these operations and, ideally, we can use the simplest implementation that satisfies all the application's requirements. For this reason, we discuss two broad categories of graph representations.

## 12.1 AdjacencyMatrix: Representing a Graph by a Matrix
<!-- passage ods-12.1 https://opendatastructures.org/ods-python/12_1_AdjacencyMatrix_Repres.html -->

An adjacency matrix is a way of representing an n vertex graph G=(V,E) by an n×n matrix, a, whose entries are boolean values.

The matrix entry a[i][j] is defined as

a[i][j]=true if (i,j)∈E; false otherwise

The adjacency matrix for the graph in Figure 12.1 is shown in Figure 12.2.

In this representation, the operations add_edge(i,j), remove_edge(i,j), and has_edge(i,j) just involve setting or reading the matrix entry a[i][j]:

These operations clearly take constant time per operation.

Figure 12.2: A graph and its adjacency matrix.

Where the adjacency matrix performs poorly is with the out_edges(i) and in_edges(i) operations. To implement these, we must scan all n entries in the corresponding row or column of a and gather up all the indices, j, where a[i][j], respectively a[j][i], is true. These operations clearly take O(n) time per operation.

Another drawback of the adjacency matrix representation is that it is large. It stores an n×n boolean matrix, so it requires at least n^2 bits of memory. The implementation here uses a matrix of values so it actually uses on the order of n^2 bytes of memory. A more careful implementation, which packs w boolean values into each word of memory, could reduce this space usage to O(n^2/w) words of memory.

Theorem 12.1 The AdjacencyMatrix data structure implements the Graph interface. An AdjacencyMatrix supports the operations

- add_edge(i,j), remove_edge(i,j), and has_edge(i,j) in constant time per operation; and

- in_edges(i), and out_edges(i) in O(n) time per operation.

The space used by an AdjacencyMatrix is O(n^2).

Despite its high memory requirements and poor performance of the in_edges(i) and out_edges(i) operations, an AdjacencyMatrix can still be useful for some applications. In particular, when the graph G is dense, i.e., it has close to n^2 edges, then a memory usage of n^2 may be acceptable.

The AdjacencyMatrix data structure is also commonly used because algebraic operations on the matrix a can be used to efficiently compute properties of the graph G. This is a topic for a course on algorithms, but we point out one such property here: If we treat the entries of a as integers (1 for true and 0 for false) and multiply a by itself using matrix multiplication then we get the matrix a^2. Recall, from the definition of matrix multiplication, that

a⊕2[i][j]=Σ_{k=0}^{n-1} a[i][k]·a[k][j].

Interpreting this sum in terms of the graph G, this formula counts the number of vertices, k, such that G contains both edges (i,k) and (k,j). That is, it counts the number of paths from i to j (through intermediate vertices, k) whose length is exactly two. This observation is the foundation of an algorithm that computes the shortest paths between all pairs of vertices in G using only O(log n) matrix multiplications.

## 12.2 AdjacencyLists: A Graph as a Collection of Lists
<!-- passage ods-12.2 https://opendatastructures.org/ods-python/12_2_AdjacencyLists_Graph_a.html -->

Adjacency list representations of graphs take a more vertex-centric approach. There are many possible implementations of adjacency lists. In this section, we present a simple one. At the end of the section, we discuss different possibilities. In an adjacency list representation, the graph G=(V,E) is represented as an array, adj, of lists. The list adj[i] contains a list of all the vertices adjacent to vertex i. That is, it contains every index j such that (i,j)∈E.

(An example is shown in Figure 12.3.) In this particular implementation, we represent each list in adj as ArrayStack, because we would like constant time access by position. Other options are also possible. Specifically, we could have implemented adj as a DLList.

Figure 12.3: A graph and its adjacency lists

The add_edge(i,j) operation just appends the value j to the list adj[i]:

This takes constant time.

The remove_edge(i,j) operation searches through the list adj[i] until it finds j and then removes it:

This takes O(deg(i)) time, where deg(i) (the degree of i) counts the number of edges in E that have i as their source.

The has_edge(i,j) operation is similar; it searches through the list adj[i] until it finds j (and returns true), or reaches the end of the list (and returns false):

This also takes O(deg(i)) time.

The out_edges(i) operation is very simple; it returns the list adj[i]:

The in_edges(i) operation is much more work. It scans over every vertex j checking if the edge (i,j) exists and, if so, adding j to the output list:

This operation is very slow. It scans the adjacency list of every vertex, so it takes O(n + m) time.

The following theorem summarizes the performance of the above data structure:

Theorem 12.2 The AdjacencyLists data structure implements the Graph interface. An AdjacencyLists supports the operations

- add_edge(i,j) in constant time per operation;

- remove_edge(i,j) and has_edge(i,j) in O(deg(i)) time per operation;

- in_edges(i) in O(n+m) time per operation.

The space used by a AdjacencyLists is O(n+m).

As alluded to earlier, there are many different choices to be made when implementing a graph as an adjacency list. Some questions that come up include:

- What type of collection should be used to store each element of adj? One could use an array-based list, a linked-list, or even a hashtable.

- Should there be a second adjacency list, inadj, that stores, for each i, the list of vertices, j, such that (j,i)∈E? This can greatly reduce the running-time of the in_edges(i) operation, but requires slightly more work when adding or removing edges.

- Should the entry for the edge (i,j) in adj[i] be linked by a reference to the corresponding entry in inadj[j]?

- Should edges be first-class objects with their own associated data? In this way, adj would contain lists of edges rather than lists of vertices (integers).

Most of these questions come down to a tradeoff between complexity (and space) of implementation and performance features of the implementation.

## 12.3 Graph Traversal
<!-- passage ods-12.3 https://opendatastructures.org/ods-python/12_3_Graph_Traversal.html -->

In this section we present two algorithms for exploring a graph, starting at one of its vertices, i, and finding all vertices that are reachable from i. Both of these algorithms are best suited to graphs represented using an adjacency list representation. Therefore, when analyzing these algorithms we will assume that the underlying representation is an AdjacencyLists.

## 12.3.1 Breadth-First Search
<!-- passage ods-12.3.1 https://opendatastructures.org/ods-python/12_3_Graph_Traversal.html#SECTION001531000000000000000 -->

The bread-first-search algorithm starts at a vertex i and visits, first the neighbours of i, then the neighbours of the neighbours of i, then the neighbours of the neighbours of the neighbours of i, and so on.

This algorithm is a generalization of the breadth-first traversal algorithm for binary trees (Section 6.1.2), and is very similar; it uses a queue, q, that initially contains only i. It then repeatedly extracts an element from q and adds its neighbours to q, provided that these neighbours have never been in q before. The only major difference between the breadth-first-search algorithm for graphs and the one for trees is that the algorithm for graphs has to ensure that it does not add the same vertex to q more than once. It does this by using an auxiliary boolean array, seen, that tracks which vertices have already been discovered.

An example of running bfs(g,0) on the graph from Figure 12.1 is shown in Figure 12.4. Different executions are possible, depending on the ordering of the adjacency lists; Figure 12.4 uses the adjacency lists in Figure 12.3.

Figure 12.4: An example of bread-first-search starting at node 0. Nodes are labelled with the order in which they are added to q. Edges that result in nodes being added to q are drawn in black, other edges are drawn in grey.

Analyzing the running-time of the bfs(g,i) routine is fairly straightforward. The use of the seen array ensures that no vertex is added to q more than once. Adding (and later removing) each vertex from q takes constant time per vertex for a total of O(n) time. Since each vertex is processed by the inner loop at most once, each adjacency list is processed at most once, so each edge of G is processed at most once. This processing, which is done in the inner loop takes constant time per iteration, for a total of O(m) time. Therefore, the entire algorithm runs in O(n+m) time.

The following theorem summarizes the performance of the bfs(g,r) algorithm.

Theorem 12.3 When given as input a Graph, g, that is implemented using the AdjacencyLists data structure, the bfs(g,r) algorithm runs in O(n+m) time.

A breadth-first traversal has some very special properties. Calling bfs(g,r) will eventually enqueue (and eventually dequeue) every vertex j such that there is a directed path from r to j. Moreover, the vertices at distance 0 from r (r itself) will enter q before the vertices at distance 1, which will enter q before the vertices at distance 2, and so on. Thus, the bfs(g,r) method visits vertices in increasing order of distance from r and vertices that cannot be reached from r are never visited at all.

A particularly useful application of the breadth-first-search algorithm is, therefore, in computing shortest paths. To compute the shortest path from r to every other vertex, we use a variant of bfs(g,r) that uses an auxilliary array, p, of length n. When a new vertex j is added to q, we set p[j]←i. In this way, p[j] becomes the second last node on a shortest path from r to j. Repeating this, by taking p[p[j], p[p[p[j]]], and so on we can reconstruct the (reversal of) a shortest path from r to j.

## 12.3.2 Depth-First Search
<!-- passage ods-12.3.2 https://opendatastructures.org/ods-python/12_3_Graph_Traversal.html#SECTION001532000000000000000 -->

The depth-first-search algorithm is similar to the standard algorithm for traversing binary trees; it first fully explores one subtree before returning to the current node and then exploring the other subtree. Another way to think of depth-first-search is by saying that it is similar to breadth-first search except that it uses a stack instead of a queue.

During the execution of the depth-first-search algorithm, each vertex, i, is assigned a colour, c[i]: white if we have never seen the vertex before, grey if we are currently visiting that vertex, and black if we are done visiting that vertex. The easiest way to think of depth-first-search is as a recursive algorithm. It starts by visiting r. When visiting a vertex i, we first mark i as grey. Next, we scan i's adjacency list and recursively visit any white vertex we find in this list. Finally, we are done processing i, so we colour i black and return.

An example of the execution of this algorithm is shown in Figure 12.5.

Figure 12.5: An example of depth-first-search starting at node 0. Nodes are labelled with the order in which they are processed. Edges that result in a recursive call are drawn in black, other edges are drawn in grey.

Although depth-first-search may best be thought of as a recursive algorithm, recursion is not the best way to implement it. Indeed, the code given above will fail for many large graphs by causing a stack overflow. An alternative implementation is to replace the recursion stack with an explicit stack, s. The following implementation does just that:

In the preceding code, when the next vertex, i, is processed, i is coloured grey and then replaced, on the stack, with its adjacent vertices. During the next iteration, one of these vertices will be visited.

Not surprisingly, the running times of dfs(g,r) and dfs2(g,r) are the same as that of bfs(g,r):

Theorem 12.4 When given as input a Graph, g, that is implemented using the AdjacencyLists data structure, the dfs(g,r) and dfs2(g,r) algorithms each run in O(n+m) time.

As with the breadth-first-search algorithm, there is an underlying tree associated with each execution of depth-first-search. When a node i≠r goes from white to grey, this is because dfs(g,i,c) was called recursively while processing some node i'. (In the case of dfs2(g,r) algorithm, i is one of the nodes that replaced i' on the stack.) If we think of i' as the parent of i, then we obtain a tree rooted at r. In Figure 12.5, this tree is a path from vertex 0 to vertex 11.

An important property of the depth-first-search algorithm is the following: Suppose that when node i is coloured grey, there exists a path from i to some other node j that uses only white vertices. Then j will be coloured first grey then black before i is coloured black. (This can be proven by contradiction, by considering any path P from i to j.)

One application of this property is the detection of cycles. Refer to Figure 12.6. Consider some cycle, C, that can be reached from r. Let i be the first node of C that is coloured grey, and let j be the node that precedes i on the cycle C. Then, by the above property, j will be coloured grey and the edge (j,i) will be considered by the algorithm while i is still grey. Thus, the algorithm can conclude that there is a path, P, from i to j in the depth-first-search tree and the edge (j,i) exists. Therefore, P is also a cycle.

Figure 12.6: The depth-first-search algorithm can be used to detect cycles in G. The node j is coloured grey while i is still grey. This implies that there is a path, P, from i to j in the depth-first-search tree, and the edge (j,i) implies that P is also a cycle.
