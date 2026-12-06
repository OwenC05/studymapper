# 10. Heaps

From *Open Data Structures (in pseudocode)* by Pat Morin (https://opendatastructures.org/ods-python/), CC BY 2.5 CA. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.

## 10 Heaps (chapter introduction)
<!-- passage ods-10 https://opendatastructures.org/ods-python/10_Heaps.html -->

In this chapter, we discuss two implementations of the extremely useful priority Queue data structure. Both of these structures are a special kind of binary tree called a heap, which means ``a disorganized pile.'' This is in contrast to binary search trees that can be thought of as a highly organized pile.

The first heap implementation uses an array to simulate a complete binary tree. This very fast implementation is the basis of one of the fastest known sorting algorithms, namely heapsort (see Section 11.1.3). The second implementation is based on more flexible binary trees. It supports a meld(h) operation that allows the priority queue to absorb the elements of a second priority queue h.

opendatastructures.org var _gaq = _gaq || []; _gaq.push(['_setAccount', 'UA-5860680-3']); _gaq.push(['_trackPageview']); (function() { var ga = document.createElement('script'); ga.type = 'text/javascript';ga.async = true; ga.src = ('https:' == document.location.protocol ? 'https://ssl': 'http://www') + '.google-analytics.com/ga.js'; var s = document.getElementsByTagName('script')[0]; s.parentNode.insertBefore(ga, s); })();

## 10.1 BinaryHeap: An Implicit Binary Tree
<!-- passage ods-10.1 https://opendatastructures.org/ods-python/10_1_BinaryHeap_Implicit_Bi.html -->

Our first implementation of a (priority) Queue is based on a technique that is over four hundred years old. Eytzinger's method allows us to represent a complete binary tree as an array by laying out the nodes of the tree in breadth-first order (see Section 6.1.2). In this way, the root is stored at position 0, the root's left child is stored at position 1, the root's right child at position 2, the left child of the left child of the root is stored at position 3, and so on. See Figure 10.1.

Figure 10.1: Eytzinger's method represents a complete binary tree as an array.

If we apply Eytzinger's method to a sufficiently large tree, some patterns emerge. The left child of the node at index i is at index left(i)=2i+1 and the right child of the node at index i is at index right(i)=2i+2. The parent of the node at index i is at index parent(i)=(i-1)/2.

A BinaryHeap uses this technique to implicitly represent a complete binary tree in which the elements are heap-ordered: The value stored at any index i is not smaller than the value stored at index parent(i), with the exception of the root value, i=0. It follows that the smallest value in the priority Queue is therefore stored at position 0 (the root).

In a BinaryHeap, the n elements are stored in an array a:

Implementing the add(x) operation is fairly straightforward. As with all array-based structures, we first check to see if a is full (by checking if length(a)=n) and, if so, we grow a. Next, we place x at location a[n] and increment n. At this point, all that remains is to ensure that we maintain the heap property. We do this by repeatedly swapping x with its parent until x is no longer smaller than its parent. See Figure 10.2.

Figure 10.2: Adding the value 6 to a BinaryHeap.

Implementing the remove() operation, which removes the smallest value from the heap, is a little trickier. We know where the smallest value is (at the root), but we need to replace it after we remove it and ensure that we maintain the heap property.

The easiest way to do this is to replace the root with the value a[n-1], delete that value, and decrement n. Unfortunately, the new root element is now probably not the smallest element, so it needs to be moved downwards. We do this by repeatedly comparing this element to its two children. If it is the smallest of the three then we are done. Otherwise, we swap this element with the smallest of its two children and continue.

Figure 10.3: Removing the minimum value, 4, from a BinaryHeap.

As with other array-based structures, we will ignore the time spent in calls to resize(), since these can be accounted for using the amortization argument from Lemma 2.1. The running times of both add(x) and remove() then depend on the height of the (implicit) binary tree. Luckily, this is a complete binary tree; every level except the last has the maximum possible number of nodes. Therefore, if the height of this tree is h, then it has at least 2^h nodes. Stated another way

n≥2^h.

Taking logarithms on both sides of this equation gives

h≤log n.

Therefore, both the add(x) and remove() operation run in O(log n) time.

## 10.1.1 Summary
<!-- passage ods-10.1.1 https://opendatastructures.org/ods-python/10_1_BinaryHeap_Implicit_Bi.html#SECTION001311000000000000000 -->

The following theorem summarizes the performance of a BinaryHeap:

Theorem 10.1 A BinaryHeap implements the (priority) Queue interface. Ignoring the cost of calls to resize(), a BinaryHeap supports the operations add(x) and remove() in O(log n) time per operation.

Furthermore, beginning with an empty BinaryHeap, any sequence of m add(x) and remove() operations results in a total of O(m) time spent during all calls to resize().

## 10.2 MeldableHeap: A Randomized Meldable Heap
<!-- passage ods-10.2 https://opendatastructures.org/ods-python/10_2_MeldableHeap_Randomize.html -->

In this section, we describe the MeldableHeap, a priority Queue implementation in which the underlying structure is also a heap-ordered binary tree. However, unlike a BinaryHeap in which the underlying binary tree is completely defined by the number of elements, there are no restrictions on the shape of the binary tree that underlies a MeldableHeap; anything goes.

The add(x) and remove() operations in a MeldableHeap are implemented in terms of the merge(h_1,h_2) operation. This operation takes two heap nodes h_1 and h_2 and merges them, returning a heap node that is the root of a heap that contains all elements in the subtree rooted at h_1 and all elements in the subtree rooted at h_2.

The nice thing about a merge(h_1,h_2) operation is that it can be defined recursively. See Figure 10.4. If either h_1 or h_2 is nil, then we are merging with an empty set, so we return h_2 or h_1, respectively. Otherwise, assume h_1.x≤h_2.x since, if h_1.x>h_2.x, then we can reverse the roles of h_1 and h_2. Then we know that the root of the merged heap will contain h_1.x, and we can recursively merge h_2 with h_1.left or h_1.right, as we wish. This is where randomization comes in, and we toss a coin to decide whether to merge h_2 with h_1.left or h_1.right:

Figure 10.4: Merging h_1 and h_2 is done by merging h_2 with one of h_1.left or h_1.right.

In the next section, we show that merge(h_1,h_2) runs in O(log n) expected time, where n is the total number of elements in h_1 and h_2.

With access to a merge(h_1,h_2) operation, the add(x) operation is easy. We create a new node u containing x and then merge u with the root of our heap:

This takes O(log(n+1))=O(log n) expected time.

The remove() operation is similarly easy. The node we want to remove is the root, so we just merge its two children and make the result the root:

Again, this takes O(log n) expected time.

Additionally, a MeldableHeap can implement many other operations in O(log n) expected time, including:

- remove(u): remove the node u (and its key u.x) from the heap.

- absorb(h): add all the elements of the MeldableHeap h to this heap, emptying h in the process.

Each of these operations can be implemented using a constant number of merge(h_1,h_2) operations that each take O(log n) expected time.

## 10.2.1 Analysis of merge(h_1,h_2)
<!-- passage ods-10.2.1 https://opendatastructures.org/ods-python/10_2_MeldableHeap_Randomize.html#SECTION001321000000000000000 -->

The analysis of merge(h_1,h_2) is based on the analysis of a random walk in a binary tree. A random walk in a binary tree starts at the root of the tree. At each step in the random walk, a coin is tossed and, depending on the result of this coin toss, the walk proceeds to the left or to the right child of the current node. The walk ends when it falls off the tree (the current node becomes nil).

The following lemma is somewhat remarkable because it does not depend at all on the shape of the binary tree:

Lemma 10.1 The expected length of a random walk in a binary tree with n nodes is at most log(n+1).

Proof. The proof is by induction on n. In the base case, n=0 and the walk has length 0=log(n+1). Suppose now that the result is true for all non-negative integers n'<n.

Let n_1 denote the size of the root's left subtree, so that n_2=n-n_1-1 is the size of the root's right subtree. Starting at the root, the walk takes one step and then continues in a subtree of size n_1 or n_2. By our inductive hypothesis, the expected length of the walk is then

E[W]=1 + 1/2 log(n_1+1) + 1/2 log(n_2+1),

since each of n_1 and n_2 are less than n. Since log is a concave function, E[W] is maximized when n_1=n_2=(n-1)/2. Therefore, the expected number of steps taken by the random walk is

E[W]=1 + 1/2 log(n_1+1) + 1/2 log(n_2+1)

≤1 + log((n-1)/2+1)

=1 + log((n+1)/2)

=log(n+1).

We make a quick digression to note that, for readers who know a little about information theory, the proof of Lemma 10.1 can be stated in terms of entropy.

Proof. [Information Theoretic Proof of Lemma 10.1] Let d_i denote the depth of the ith external node and recall that a binary tree with n nodes has n+1 external nodes. The probability of the random walk reaching the ith external node is exactly p_i=1/2^{d_i}, so the expected length of the random walk is given by

H=Σ_{i=0}^n p_id_i=Σ_{i=0}^n p_i log(2^{d_i})=Σ_{i=0}^np_i log(1/p_i)

The right hand side of this equation is easily recognizable as the entropy of a probability distribution over n+1 elements. A basic fact about the entropy of a distribution over n+1 elements is that it does not exceed log(n+1), which proves the lemma.

With this result on random walks, we can now easily prove that the running time of the merge(h_1,h_2) operation is O(log n).

Lemma 10.2 If h_1 and h_2 are the roots of two heaps containing n_1 and n_2 nodes, respectively, then the expected running time of merge(h_1,h_2) is at most O(log n), where n=n_1+n_2.

Proof. Each step of the merge algorithm takes one step of a random walk, either in the heap rooted at h_1 or the heap rooted at h_2. The algorithm terminates when either of these two random walks fall out of its corresponding tree (when h_1=nil or h_2=nil). Therefore, the expected number of steps performed by the merge algorithm is at most

log(n_1+1) + log(n_2+1)≤2 log n.

## 10.2.2 Summary
<!-- passage ods-10.2.2 https://opendatastructures.org/ods-python/10_2_MeldableHeap_Randomize.html#SECTION001322000000000000000 -->

The following theorem summarizes the performance of a MeldableHeap:

Theorem 10.2 A MeldableHeap implements the (priority) Queue interface. A MeldableHeap supports the operations add(x) and remove() in O(log n) expected time per operation.
