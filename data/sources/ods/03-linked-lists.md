# 3. Linked Lists

From *Open Data Structures (in pseudocode)* by Pat Morin (https://opendatastructures.org/ods-python/), CC BY 2.5 CA. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.

## 3 Linked Lists (chapter introduction)
<!-- passage ods-3 https://opendatastructures.org/ods-python/3_Linked_Lists.html -->

In this chapter, we continue to study implementations of the List interface, this time using pointer-based data structures rather than arrays. The structures in this chapter are made up of nodes that contain the list items. Using references (pointers), the nodes are linked together into a sequence. We first study singly-linked lists, which can implement Stack and (FIFO) Queue operations in constant time per operation and then move on to doubly-linked lists, which can implement Deque operations in constant time.

Linked lists have advantages and disadvantages when compared to array-based implementations of the List interface. The primary disadvantage is that we lose the ability to access any element using get(i) or set(i,x) in constant time. Instead, we have to walk through the list, one element at a time, until we reach the ith element. The primary advantage is that they are more dynamic: Given a reference to any list node u, we can delete u or insert a node adjacent to u in constant time. This is true no matter where u is in the list.

## 3.1 SLList: A Singly-Linked List
<!-- passage ods-3.1 https://opendatastructures.org/ods-python/3_1_SLList_Singly_Linked_Li.html -->

An SLList (singly-linked list) is a sequence of Nodes. Each node u stores a data value u.x and a reference u.next to the next node in the sequence. For the last node w in the sequence, w.next=nil

For efficiency, an SLList uses variables head and tail to keep track of the first and last node in the sequence, as well as an integer n to keep track of the length of the sequence:

A sequence of Stack and Queue operations on an SLList is illustrated in Figure 3.1.

Figure 3.1: A sequence of Queue (add(x) and remove()) and Stack (push(x) and pop()) operations on an SLList.

An SLList can efficiently implement the Stack operations push() and pop() by adding and removing elements at the head of the sequence. The push() operation simply creates a new node u with data value x, sets u.next to the old head of the list and makes u the new head of the list. Finally, it increments n since the size of the SLList has increased by one:

The pop() operation, after checking that the SLList is not empty, removes the head by setting head←head.next and decrementing n. A special case occurs when the last element is being removed, in which case tail is set to nil:

Clearly, both the push(x) and pop() operations run in O(1) time.

## 3.1.1 Queue Operations
<!-- passage ods-3.1.1 https://opendatastructures.org/ods-python/3_1_SLList_Singly_Linked_Li.html#SECTION00611000000000000000 -->

An SLList can also implement the FIFO queue operations add(x) and remove() in constant time. Removals are done from the head of the list, and are identical to the pop() operation:

Additions, on the other hand, are done at the tail of the list. In most cases, this is done by setting tail.next=u, where u is the newly created node that contains x. However, a special case occurs when n=0, in which case tail=head=nil. In this case, both tail and head are set to u.

Clearly, both add(x) and remove() take constant time.

## 3.1.2 Summary
<!-- passage ods-3.1.2 https://opendatastructures.org/ods-python/3_1_SLList_Singly_Linked_Li.html#SECTION00612000000000000000 -->

The following theorem summarizes the performance of an SLList:

Theorem 3.1 An SLList implements the Stack and (FIFO) Queue interfaces. The push(x), pop(), add(x) and remove() operations run in O(1) time per operation.

An SLList nearly implements the full set of Deque operations. The only missing operation is removing from the tail of an SLList. Removing from the tail of an SLList is difficult because it requires updating the value of tail so that it points to the node w that precedes tail in the SLList; this is the node w such that w.next=tail. Unfortunately, the only way to get to w is by traversing the SLList starting at head and taking n-2 steps.

## 3.2 DLList: A Doubly-Linked List
<!-- passage ods-3.2 https://opendatastructures.org/ods-python/3_2_DLList_Doubly_Linked_Li.html -->

A DLList (doubly-linked list) is very similar to an SLList except that each node u in a DLList has references to both the node u.next that follows it and the node u.prev that precedes it.

When implementing an SLList, we saw that there were always several special cases to worry about. For example, removing the last element from an SLList or adding an element to an empty SLList requires care to ensure that head and tail are correctly updated. In a DLList, the number of these special cases increases considerably. Perhaps the cleanest way to take care of all these special cases in a DLList is to introduce a dummy node. This is a node that does not contain any data, but acts as a placeholder so that there are no special nodes; every node has both a next and a prev, with dummy acting as the node that follows the last node in the list and that precedes the first node in the list. In this way, the nodes of the list are (doubly-)linked into a cycle, as illustrated in Figure 3.2.

Figure 3.2: A DLList containing a,b,c,d,e.

Finding the node with a particular index in a DLList is easy; we can either start at the head of the list (dummy.next) and work forward, or start at the tail of the list (dummy.prev) and work backward. This allows us to reach the ith node in O(1+ min {i,n-i}) time:

The get(i) and set(i,x) operations are now also easy. We first find the ith node and then get or set its x value:

The running time of these operations is dominated by the time it takes to find the ith node, and is therefore O(1+ min {i,n-i}).

## 3.2.1 Adding and Removing
<!-- passage ods-3.2.1 https://opendatastructures.org/ods-python/3_2_DLList_Doubly_Linked_Li.html#SECTION00621000000000000000 -->

If we have a reference to a node w in a DLList and we want to insert a node u before w, then this is just a matter of setting u.next=w, u.prev=w.prev, and then adjusting u.prev.next and u.next.prev. (See Figure 3.3.) Thanks to the dummy node, there is no need to worry about w.prev or w.next not existing.

Figure 3.3: Adding the node u before the node w in a DLList.

Now, the list operation add(i,x) is trivial to implement. We find the ith node in the DLList and insert a new node u that contains x just before it.

The only non-constant part of the running time of add(i,x) is the time it takes to find the ith node (using get_node(i)). Thus, add(i,x) runs in O(1+ min {i, n-i}) time.

Removing a node w from a DLList is easy. We only need to adjust pointers at w.next and w.prev so that they skip over w. Again, the use of the dummy node eliminates the need to consider any special cases:

Now the remove(i) operation is trivial. We find the node with index i and remove it:

Again, the only expensive part of this operation is finding the ith node using get_node(i), so remove(i) runs in O(1+ min {i, n-i}) time.

## 3.2.2 Summary
<!-- passage ods-3.2.2 https://opendatastructures.org/ods-python/3_2_DLList_Doubly_Linked_Li.html#SECTION00622000000000000000 -->

The following theorem summarizes the performance of a DLList:

Theorem 3.2 A DLList implements the List interface. In this implementation, the get(i), set(i,x), add(i,x) and remove(i) operations run in O(1+ min {i,n-i}) time per operation.

It is worth noting that, if we ignore the cost of the get_node(i) operation, then all operations on a DLList take constant time. Thus, the only expensive part of operations on a DLList is finding the relevant node. Once we have the relevant node, adding, removing, or accessing the data at that node takes only constant time.

This is in sharp contrast to the array-based List implementations of Chapter 2; in those implementations, the relevant array item can be found in constant time. However, addition or removal requires shifting elements in the array and, in general, takes non-constant time.

For this reason, linked list structures are well-suited to applications where references to list nodes can be obtained through external means.
