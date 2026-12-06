# 2. Array-Based Lists

From *Open Data Structures (in pseudocode)* by Pat Morin (https://opendatastructures.org/ods-python/), CC BY 2.5 CA. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.

## 2 Array-Based Lists (chapter introduction)
<!-- passage ods-2 https://opendatastructures.org/ods-python/2_Array_Based_Lists.html -->

In this chapter, we will study implementations of the List and Queue interfaces where the underlying data is stored in an array, called the backing array. The following table summarizes the running times of operations for the data structures presented in this chapter:

get(i)/set(i,x) add(i,x)/remove(i)

ArrayStack O(1) O(n-i)

ArrayDeque O(1) O(min {i,n-i})

DualArrayDeque O(1) O(min {i,n-i})

RootishArrayStack O(1) O(n-i)

Data structures that work by storing data in a single array have many advantages and limitations in common:

- Arrays offer constant time access to any value in the array. This is what allows get(i) and set(i,x) to run in constant time.

- Arrays are not very dynamic. Adding or removing an element near the middle of a list means that a large number of elements in the array need to be shifted to make room for the newly added element or to fill in the gap created by the deleted element. This is why the operations add(i,x) and remove(i) have running times that depend on n and i.

- Arrays cannot expand or shrink. When the number of elements in the data structure exceeds the size of the backing array, a new array needs to be allocated and the data from the old array needs to be copied into the new array. This is an expensive operation.

The third point is important. The running times cited in the table above do not include the cost associated with growing and shrinking the backing array. We will see that, if carefully managed, the cost of growing and shrinking the backing array does not add much to the cost of an average operation. More precisely, if we start with an empty data structure, and perform any sequence of m add(i,x) or remove(i) operations, then the total cost of growing and shrinking the backing array, over the entire sequence of m operations is O(m). Although some individual operations are more expensive, the amortized cost, when amortized over all m operations, is only O(1) per operation.

## 2.1 ArrayStack: Fast Stack Operations Using an Array
<!-- passage ods-2.1 https://opendatastructures.org/ods-python/2_1_ArrayStack_Fast_Stack_O.html -->

An ArrayStack implements the list interface using an array a, called the backing array. The list element with index i is stored in a[i]. At most times, a is larger than strictly necessary, so an integer n is used to keep track of the number of elements actually stored in a. In this way, the list elements are stored in a[0],...,a[n-1] and, at all times, length(a)≥n.

## 2.1.1 The Basics
<!-- passage ods-2.1.1 https://opendatastructures.org/ods-python/2_1_ArrayStack_Fast_Stack_O.html#SECTION00511000000000000000 -->

Accessing and modifying the elements of an ArrayStack using get(i) and set(i,x) is trivial. After performing any necessary bounds-checking we simply return or set, respectively, a[i].

The operations of adding and removing elements from an ArrayStack are illustrated in Figure 2.1. To implement the add(i,x) operation, we first check if a is already full. If so, we call the method resize() to increase the size of a. How resize() is implemented will be discussed later. For now, it is sufficient to know that, after a call to resize(), we can be sure that length(a)>n. With this out of the way, we now shift the elements a[i],...,a[n-1] right by one position to make room for x, set a[i] equal to x, and increment n.

Figure 2.1: A sequence of add(i,x) and remove(i) operations on an ArrayStack. Arrows denote elements being copied. Operations that result in a call to resize() are marked with an asterisk.

If we ignore the cost of the potential call to resize(), then the cost of the add(i,x) operation is proportional to the number of elements we have to shift to make room for x. Therefore the cost of this operation (ignoring the cost of resizing a) is O(n-i).

Implementing the remove(i) operation is similar. We shift the elements a[i+1],...,a[n-1] left by one position (overwriting a[i]) and decrease the value of n. After doing this, we check if n is getting much smaller than length(a) by checking if length(a)≥3n. If so, then we call resize() to reduce the size of a.

If we ignore the cost of the resize() method, the cost of a remove(i) operation is proportional to the number of elements we shift, which is O(n-i).

## 2.1.2 Growing and Shrinking
<!-- passage ods-2.1.2 https://opendatastructures.org/ods-python/2_1_ArrayStack_Fast_Stack_O.html#SECTION00512000000000000000 -->

The resize() method is fairly straightforward; it allocates a new array b whose size is 2n and copies the n elements of a into the first n positions in b, and then sets a to b. Thus, after a call to resize(), length(a)=2n.

Analyzing the actual cost of the resize() operation is easy. It allocates an array b of size 2n and copies the n elements of a into b. This takes O(n) time.

The running time analysis from the previous section ignored the cost of calls to resize(). In this section we analyze this cost using a technique known as amortized analysis. This technique does not try to determine the cost of resizing during each individual add(i,x) and remove(i) operation. Instead, it considers the cost of all calls to resize() during a sequence of m calls to add(i,x) or remove(i). In particular, we will show:

Lemma 2.1 If an empty ArrayStack is created and any sequence of m≥1 calls to add(i,x) and remove(i) are performed, then the total time spent during all calls to resize() is O(m).

Proof. We will show that any time resize() is called, the number of calls to add or remove since the last call to resize() is at least n/2-1. Therefore, if n_i denotes the value of n during the ith call to resize() and r denotes the number of calls to resize(), then the total number of calls to add(i,x) or remove(i) is at least

Σ_{i=1}^r (n_i/2-1)≤m,

which is equivalent to

Σ_{i=1}^r n_i≤2m + 2r.

On the other hand, the total time spent during all calls to resize() is

Σ_{i=1}^r O(n_i)≤O(m+r)=O(m),

since r is not more than m. All that remains is to show that the number of calls to add(i,x) or remove(i) between the (i-1)th and the ith call to resize() is at least n_i/2.

There are two cases to consider. In the first case, resize() is being called by add(i,x) because the backing array a is full, i.e., length(a)=n=n_i. Consider the previous call to resize(): after this previous call, the size of a was length(a), but the number of elements stored in a was at most length(a)/2=n_i/2. But now the number of elements stored in a is n_i=length(a), so there must have been at least n_i/2 calls to add(i,x) since the previous call to resize().

The second case occurs when resize() is being called by remove(i) because length(a)≥3n=3n_i. Again, after the previous call to resize() the number of elements stored in a was at least length(a)/2-1. Now there are n_i≤length(a)/3 elements stored in a. Therefore, the number of remove(i) operations since the last call to resize() is at least

R ≥length(a)/2 - 1 - length(a)/3

=length(a)/6 - 1

=(length(a)/3)/2 - 1

≥n_i/2 -1.

In either case, the number of calls to add(i,x) or remove(i) that occur between the (i-1)th call to resize() and the ith call to resize() is at least n_i/2-1, as required to complete the proof.

## 2.1.3 Summary
<!-- passage ods-2.1.3 https://opendatastructures.org/ods-python/2_1_ArrayStack_Fast_Stack_O.html#SECTION00513000000000000000 -->

The following theorem summarizes the performance of an ArrayStack:

Theorem 2.1 An ArrayStack implements the List interface. Ignoring the cost of calls to resize(), an ArrayStack supports the operations

- get(i) and set(i,x) in O(1) time per operation; and

- add(i,x) and remove(i) in O(1+n-i) time per operation.

Furthermore, beginning with an empty ArrayStack and performing any sequence of m add(i,x) and remove(i) operations results in a total of O(m) time spent during all calls to resize().

The ArrayStack is an efficient way to implement a Stack. In particular, we can implement push(x) as add(n,x) and pop() as remove(n-1), in which case these operations will run in O(1) amortized time.

## 2.2 FastArrayStack: An Optimized ArrayStack
<!-- passage ods-2.2 https://opendatastructures.org/ods-python/2_2_FastArrayStack_Optimize.html -->

Much of the work done by an ArrayStack involves shifting (by add(i,x) and remove(i)) and copying (by resize()) of data. In a naive implementation, this would be done using for loops. It turns out that many programming environments have specific functions that are very efficient at copying and moving blocks of data. In the C programming language, there are the memcpy(d,s,n) and memmove(d,s,n) functions. In the C++ language there is the stdcopy(a_0,a_1,b) algorithm. In Java there is the System.arraycopy(s,i,d,j,n) method.

These functions are usually highly optimized and may even use special machine instructions that can do this copying much faster than we could by using a for loop. Although using these functions does not asymptotically decrease the running times, it can still be a worthwhile optimization.

In our C++ and Java implementations, the use of fast array copying functions resulted in speedups of a factor between 2 and 3, depending on the types of operations performed. Your mileage may vary.

## 2.3 ArrayQueue: An Array-Based Queue
<!-- passage ods-2.3 https://opendatastructures.org/ods-python/2_3_ArrayQueue_Array_Based_.html -->

In this section, we present the ArrayQueue data structure, which implements a FIFO (first-in-first-out) queue; elements are removed (using the remove() operation) from the queue in the same order they are added (using the add(x) operation).

Notice that an ArrayStack is a poor choice for an implementation of a FIFO queue. It is not a good choice because we must choose one end of the list upon which to add elements and then remove elements from the other end. One of the two operations must work on the head of the list, which involves calling add(i,x) or remove(i) with a value of i=0. This gives a running time proportional to n.

To obtain an efficient array-based implementation of a queue, we first notice that the problem would be easy if we had an infinite array a. We could maintain one index j that keeps track of the next element to remove and an integer n that counts the number of elements in the queue. The queue elements would always be stored in

a[j],a[j+1],...,a[j+n-1].

Initially, both j and n would be set to 0. To add an element, we would place it in a[j+n] and increment n. To remove an element, we would remove it from a[j], increment j, and decrement n.

Of course, the problem with this solution is that it requires an infinite array. An ArrayQueue simulates this by using a finite array a and modular arithmetic. This is the kind of arithmetic used when we are talking about the time of day. For example 10:00 plus five hours gives 3:00. Formally, we say that

10 + 5=15≡3 (mod 12).

We read the latter part of this equation as ``15 is congruent to 3 modulo 12.'' We can also treat mod as a binary operator, so that

15 mod 12=3.

More generally, for an integer a and positive integer m, a mod m is the unique integer r∈{0,...,m-1} such that a=r + km for some integer k. Less formally, the value r is the remainder we get when we divide a by m. In many programming languages, including C, C++, and Java, the mod operate is represented using the % symbol.

Modular arithmetic is useful for simulating an infinite array, since i mod length(a) always gives a value in the range 0,...,length(a)-1. Using modular arithmetic we can store the queue elements at array locations

a[j mod length(a)],a[(j+1) mod length(a)],...,a[(j+n-1) mod length(a)].

This treats the array a like a circular array in which array indices larger than length(a)-1 ``wrap around'' to the beginning of the array.

The only remaining thing to worry about is taking care that the number of elements in the ArrayQueue does not exceed the size of a.

A sequence of add(x) and remove() operations on an ArrayQueue is illustrated in Figure 2.2. To implement add(x), we first check if a is full and, if necessary, call resize() to increase the size of a. Next, we store x in a[(j+n) mod length(a)] and increment n.

Figure 2.2: A sequence of add(x) and remove(i) operations on an ArrayQueue. Arrows denote elements being copied. Operations that result in a call to resize() are marked with an asterisk.

To implement remove(), we first store a[j] so that we can return it later. Next, we decrement n and increment j (modulo length(a)) by setting j=(j+1) mod length(a). Finally, we return the stored value of a[j]. If necessary, we may call resize() to decrease the size of a.

Finally, the resize() operation is very similar to the resize() operation of ArrayStack. It allocates a new array, b, of size 2n and copies

a[j],a[(j+1) mod length(a)],...,a[(j+n-1) mod length(a)]

onto

b[0],b[1],...,b[n-1]

and sets j=0.

## 2.3.1 Summary
<!-- passage ods-2.3.1 https://opendatastructures.org/ods-python/2_3_ArrayQueue_Array_Based_.html#SECTION00531000000000000000 -->

The following theorem summarizes the performance of the ArrayQueue data structure:

Theorem 2.2 An ArrayQueue implements the (FIFO) Queue interface. Ignoring the cost of calls to resize(), an ArrayQueue supports the operations add(x) and remove() in O(1) time per operation. Furthermore, beginning with an empty ArrayQueue, any sequence of m add(i,x) and remove(i) operations results in a total of O(m) time spent during all calls to resize().

## 2.4 ArrayDeque: Fast Deque Operations Using an Array
<!-- passage ods-2.4 https://opendatastructures.org/ods-python/2_4_ArrayDeque_Fast_Deque_O.html -->

The ArrayQueue from the previous section is a data structure for representing a sequence that allows us to efficiently add to one end of the sequence and remove from the other end. The ArrayDeque data structure allows for efficient addition and removal at both ends. This structure implements the List interface by using the same circular array technique used to represent an ArrayQueue.

The get(i) and set(i,x) operations on an ArrayDeque are straightforward. They get or set the array element a[(j+i) mod length(a)].

The implementation of add(i,x) is a little more interesting. As usual, we first check if a is full and, if necessary, call resize() to resize a. Remember that we want this operation to be fast when i is small (close to 0) or when i is large (close to n). Therefore, we check if i<n/2. If so, we shift the elements a[0],...,a[i-1] left by one position. Otherwise (i≥n/2), we shift the elements a[i],...,a[n-1] right by one position. See Figure 2.3 for an illustration of add(i,x) and remove(x) operations on an ArrayDeque.

Figure 2.3: A sequence of add(i,x) and remove(i) operations on an ArrayDeque. Arrows denote elements being copied.

By doing the shifting in this way, we guarantee that add(i,x) never has to shift more than min {i, n-i} elements. Thus, the running time of the add(i,x) operation (ignoring the cost of a resize() operation) is O(1+ min {i,n-i}).

The implementation of the remove(i) operation is similar. It either shifts elements a[0],...,a[i-1] right by one position or shifts the elements a[i+1],...,a[n-1] left by one position depending on whether i<n/2. Again, this means that remove(i) never spends more than O(1+ min {i,n-i}) time to shift elements.

## 2.4.1 Summary
<!-- passage ods-2.4.1 https://opendatastructures.org/ods-python/2_4_ArrayDeque_Fast_Deque_O.html#SECTION00541000000000000000 -->

The following theorem summarizes the performance of the ArrayDeque data structure:

Theorem 2.3 An ArrayDeque implements the List interface. Ignoring the cost of calls to resize(), an ArrayDeque supports the operations

- get(i) and set(i,x) in O(1) time per operation; and

- add(i,x) and remove(i) in O(1+ min {i,n-i}) time per operation.

Furthermore, beginning with an empty ArrayDeque, performing any sequence of m add(i,x) and remove(i) operations results in a total of O(m) time spent during all calls to resize().
