# 1. Introduction (selected sections)

From *Open Data Structures (in pseudocode)* by Pat Morin (https://opendatastructures.org/ods-python/), CC BY 2.5 CA. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.

## 1.2 Interfaces
<!-- passage ods-1.2 https://opendatastructures.org/ods-python/1_2_Interfaces.html -->

When discussing data structures, it is important to understand the difference between a data structure's interface and its implementation. An interface describes what a data structure does, while an implementation describes how the data structure does it.

An interface, sometimes also called an abstract data type, defines the set of operations supported by a data structure and the semantics, or meaning, of those operations. An interface tells us nothing about how the data structure implements these operations; it only provides a list of supported operations along with specifications about what types of arguments each operation accepts and the value returned by each operation.

A data structure implementation, on the other hand, includes the internal representation of the data structure as well as the definitions of the algorithms that implement the operations supported by the data structure. Thus, there can be many implementations of a single interface. For example, in Chapter 2, we will see implementations of the List interface using arrays and in Chapter 3 we will see implementations of the List interface using pointer-based data structures. Each implements the same interface, List, but in different ways.

## 1.2.1 The Queue, Stack, and Deque Interfaces
<!-- passage ods-1.2.1 https://opendatastructures.org/ods-python/1_2_Interfaces.html#SECTION00421000000000000000 -->

The Queue interface represents a collection of elements to which we can add elements and remove the next element. More precisely, the operations supported by the Queue interface are

- add(x): add the value x to the Queue

- remove(): remove the next (previously added) value, y, from the Queue and return y

Notice that the remove() operation takes no argument. The Queue's queueing discipline decides which element should be removed. There are many possible queueing disciplines, the most common of which include FIFO, priority, and LIFO.

A FIFO (first-in-first-out) Queue, which is illustrated in Figure 1.1, removes items in the same order they were added, much in the same way a queue (or line-up) works when checking out at a cash register in a grocery store. This is the most common kind of Queue so the qualifier FIFO is often omitted. In other texts, the add(x) and remove() operations on a FIFO Queue are often called enqueue(x) and dequeue(), respectively.

Figure 1.1: A FIFO Queue.

A priority Queue, illustrated in Figure 1.2, always removes the smallest element from the Queue, breaking ties arbitrarily. This is similar to the way in which patients are triaged in a hospital emergency room. As patients arrive they are evaluated and then placed in a waiting room. When a doctor becomes available he or she first treats the patient with the most life-threatening condition. The remove(x) operation on a priority Queue is usually called delete_min() in other texts.

Figure 1.2: A priority Queue.

A very common queueing discipline is the LIFO (last-in-first-out) discipline, illustrated in Figure 1.3. In a LIFO Queue, the most recently added element is the next one removed. This is best visualized in terms of a stack of plates; plates are placed on the top of the stack and also removed from the top of the stack. This structure is so common that it gets its own name: Stack. Often, when discussing a Stack, the names of add(x) and remove() are changed to push(x) and pop(); this is to avoid confusing the LIFO and FIFO queueing disciplines.

Figure 1.3: A stack.

A Deque is a generalization of both the FIFO Queue and LIFO Queue (Stack). A Deque represents a sequence of elements, with a front and a back. Elements can be added at the front of the sequence or the back of the sequence. The names of the Deque operations are self-explanatory: add_first(x), remove_first(), add_last(x), and remove_last(). It is worth noting that a Stack can be implemented using only add_first(x) and remove_first() while a FIFO Queue can be implemented using add_last(x) and remove_first().

## 1.2.2 The List Interface: Linear Sequences
<!-- passage ods-1.2.2 https://opendatastructures.org/ods-python/1_2_Interfaces.html#SECTION00422000000000000000 -->

This book will talk very little about the FIFO Queue, Stack, or Deque interfaces. This is because these interfaces are subsumed by the List interface. A List, illustrated in Figure 1.4, represents a sequence, x_0,...,x_{n-1}, of values. The List interface includes the following operations:

- size(): return n, the length of the list

- get(i): return the value x_i

- set(i,x): set the value of x_i equal to x

- add(i,x): add x at position i, displacing x_i,...,x_{n-1};

Set x_{j+1}=x_j, for all j∈{n-1,...,i}, increment n, and set x_i=x

- remove(i) remove the value x_i, displacing x_{i+1},...,x_{n-1};

Set x_j=x_{j+1}, for all j∈{i,...,n-2} and decrement n

Notice that these operations are easily sufficient to implement the Deque interface:

add_first(x)⇒add(0,x); remove_first()⇒remove(0); add_last(x)⇒add(size(),x); remove_last()⇒remove(size()-1); --><TABLE CELLPADDING="0" ALIGN="CENTER" WIDTH="100<TR VALIGN="MIDDLE"><TD NOWRAP WIDTH="50 WIDTH="84" HEIGHT="31" ALIGN="MIDDLE" BORDER="0" SRC="img106.png" ALT=" add_first(x)"></TD><TD WIDTH="10" ALIGN="CENTER" NOWRAP><IMG WIDTH="20" HEIGHT="29" ALIGN="MIDDLE" BORDER="0" SRC="img107.png" ALT="⇒"></TD><TD ALIGN="LEFT" NOWRAP WIDTH="50 WIDTH="64" HEIGHT="31" ALIGN="MIDDLE" BORDER="0" SRC="img108.png" ALT=" add(0,x)"></TD><TD CLASS="eqno" WIDTH=10 ALIGN="RIGHT">nbsp;</TD></TR><TR VALIGN="MIDDLE"><TD NOWRAP WIDTH="50 WIDTH="101" HEIGHT="31" ALIGN="MIDDLE" BORDER="0" SRC="img109.png" ALT=" remove_first()"></TD><TD WIDTH="10" ALIGN="CENTER" NOWRAP><IMG WIDTH="20" HEIGHT="29" ALIGN="MIDDLE" BORDER="0" SRC="img110.png" ALT="⇒"></TD><TD ALIGN="LEFT" NOWRAP WIDTH="50 WIDTH="76" HEIGHT="31" ALIGN="MIDDLE" BORDER="0" SRC="img111.png" ALT=" remove(0)"></TD><TD CLASS="eqno" WIDTH=10 ALIGN="RIGHT">nbsp;</TD></TR><TR VALIGN="MIDDLE"><TD NOWRAP WIDTH="50 WIDTH="80" HEIGHT="31" ALIGN="MIDDLE" BORDER="0" SRC="img112.png" ALT=" add_last(x)"></TD><TD WIDTH="10" ALIGN="CENTER" NOWRAP><IMG WIDTH="20" HEIGHT="29" ALIGN="MIDDLE" BORDER="0" SRC="img113.png" ALT="⇒"></TD><TD ALIGN="LEFT" NOWRAP WIDTH="50 WIDTH="93" HEIGHT="31" ALIGN="MIDDLE" BORDER="0" SRC="img114.png" ALT=" add(size(),x)"></TD><TD CLASS="eqno" WIDTH=10 ALIGN="RIGHT">nbsp;</TD></TR><TR VALIGN="MIDDLE"><TD NOWRAP WIDTH="50 WIDTH="98" HEIGHT="31" ALIGN="MIDDLE" BORDER="0" SRC="img115.png" ALT=" remove_last()"></TD><TD WIDTH="10" ALIGN="CENTER" NOWRAP><IMG WIDTH="20" HEIGHT="29" ALIGN="MIDDLE" BORDER="0" SRC="img116.png" ALT="⇒"></TD><TD ALIGN="LEFT" NOWRAP WIDTH="50 WIDTH="128" HEIGHT="31" ALIGN="MIDDLE" BORDER="0" SRC="img117.png" ALT=" remove(size()-1)"></TD><TD CLASS="eqno" WIDTH=10 ALIGN="RIGHT">nbsp;</TD></TR></TABLE></DIV><BR CLEAR="ALL"><P><DIV ALIGN="CENTER"><A NAME="fig:list"></A><A NAME="1536"></A><TABLE><CAPTION ALIGN="BOTTOM"><STRONG>Figure 1.4:</STRONG>A List represents a sequence indexed by<!-- MATH 0,1,2,...,n-1. In this List a call to get(2) would return the value c.

Although we will normally not discuss the Stack, Deque and FIFO Queue interfaces in subsequent chapters, the terms Stack and Deque are sometimes used in the names of data structures that implement the List interface. When this happens, it highlights the fact that these data structures can be used to implement the Stack or Deque interface very efficiently. For example, the ArrayDeque class is an implementation of the List interface that implements all the Deque operations in constant time per operation.

## 1.2.3 The USet Interface: Unordered Sets
<!-- passage ods-1.2.3 https://opendatastructures.org/ods-python/1_2_Interfaces.html#SECTION00423000000000000000 -->

The USet interface represents an unordered set of unique elements, which mimics a mathematical set. A USet contains n distinct elements; no element appears more than once; the elements are in no specific order. A USet supports the following operations:

- size(): return the number, n, of elements in the set

- add(x): add the element x to the set if not already present;

Add x to the set provided that there is no element y in the set such that x equals y. Return true if x was added to the set and false otherwise.

- remove(x): remove x from the set;

Find an element y in the set such that x equals y and remove y. Return y, or nil if no such element exists.

- find(x): find x in the set if it exists;

Find an element y in the set such that y equals x. Return y, or nil if no such element exists.

These definitions are a bit fussy about distinguishing x, the element we are removing or finding, from y, the element we may remove or find. This is because x and y might actually be distinct objects that are nevertheless treated as equal. Such a distinction is useful because it allows for the creation of dictionaries or maps that map keys onto values.

To create a dictionary/map, one forms compound objects called Pairs, each of which contains a key and a value. Two Pairs are treated as equal if their keys are equal. If we store some pair (k,v) in a USet and then later call the find(x) method using the pair x=(k,nil) the result will be y=(k,v). In other words, it is possible to recover the value, v, given only the key, k.

## 1.2.4 The SSet Interface: Sorted Sets
<!-- passage ods-1.2.4 https://opendatastructures.org/ods-python/1_2_Interfaces.html#SECTION00424000000000000000 -->

The SSet interface represents a sorted set of elements. An SSet stores elements from some total order, so that any two elements x and y can be compared. In code examples, this will be done with a method called compare(x,y) in which

compare(x,y)<0 if x<y; >0 if x>y; =0 if x=y

An SSet supports the size(), add(x), and remove(x) methods with exactly the same semantics as in the USet interface. The difference between a USet and an SSet is in the find(x) method:

- find(x): locate x in the sorted set;

Find the smallest element y in the set such that y≥x. Return y or nil if no such element exists.

This version of the find(x) operation is sometimes referred to as a successor search. It differs in a fundamental way from USet.find(x) since it returns a meaningful result even when there is no element equal to x in the set.

The distinction between the USet and SSet find(x) operations is very important and often missed. The extra functionality provided by an SSet usually comes with a price that includes both a larger running time and a higher implementation complexity. For example, most of the SSet implementations discussed in this book all have find(x) operations with running times that are logarithmic in the size of the set. On the other hand, the implementation of a USet as a ChainedHashTable in Chapter 5 has a find(x) operation that runs in constant expected time. When choosing which of these structures to use, one should always use a USet unless the extra functionality offered by an SSet is truly needed.

## 1.3.1 Exponentials and Logarithms
<!-- passage ods-1.3.1 https://opendatastructures.org/ods-python/1_3_Mathematical_Background.html#SECTION00431000000000000000 -->

The expression b^x denotes the number b raised to the power of x. If x is a positive integer, then this is just the value of b multiplied by itself x-1 times:

b^x=b×b×...×b.

When x is a negative integer, b^x=1/b^{-x}. When x=0, b^x=1. When b is not an integer, we can still define exponentiation in terms of the exponential function e^x (see below), which is itself defined in terms of the exponential series, but this is best left to a calculus text.

In this book, the expression log_b k denotes the base-b logarithm of k. That is, the unique value x that satisfies

b^x=k.

Most of the logarithms in this book are base 2 (binary logarithms). For these, we omit the base, so that log k is shorthand for log_2 k.

An informal, but useful, way to think about logarithms is to think of log_b k as the number of times we have to divide k by b before the result is less than or equal to 1. For example, when one does binary search, each comparison reduces the number of possible answers by a factor of 2. This is repeated until there is at most one possible answer. Therefore, the number of comparison done by binary search when there are initially at most n+1 possible answers is at most ⌈ log_2(n+1)⌉.

Another logarithm that comes up several times in this book is the natural logarithm. Here we use the notation ln k to denote log_e k, where e -- Euler's constant -- is given by

e=lim_{n→∞} (1+1/n)^n≈2.71828.

The natural logarithm comes up frequently because it is the value of a particularly common integral:

∫_1^k 1/x dx=ln k.

Two of the most common manipulations we do with logarithms are removing them from an exponent:

b^{log_b k}=k

and changing the base of a logarithm:

log_b k=(log_a k)/(log_a b).

For example, we can use these two manipulations to compare the natural and binary logarithms

ln k=(log k)/(log e)=(log k)/((ln e)/(ln 2))=(ln 2)(log k)≈0.693147 log k.

## 1.3.3 Asymptotic Notation
<!-- passage ods-1.3.3 https://opendatastructures.org/ods-python/1_3_Mathematical_Background.html#SECTION00433000000000000000 -->

When analyzing data structures in this book, we want to talk about the running times of various operations. The exact running times will, of course, vary from computer to computer and even from run to run on an individual computer. When we talk about the running time of an operation we are referring to the number of computer instructions performed during the operation. Even for simple code, this quantity can be difficult to compute exactly. Therefore, instead of analyzing running times exactly, we will use the so-called big-Oh notation: For a function f(n), O(f(n)) denotes a set of functions,

O(f(n))={g(n):there exists c>0, and n_0 such that g(n)≤c·f(n) for all n≥n_0}.

Thinking graphically, this set consists of the functions g(n) where c·f(n) starts to dominate g(n) when n is sufficiently large.

We generally use asymptotic notation to simplify functions. For example, in place of 5n log n + 8n - 200 we can write O(n log n). This is proven as follows:

5n log n + 8n - 200 ≤5n log n + 8n

≤5n log n + 8n log n for n≥2 (so that log n≥1)

≤13n log n.

This demonstrates that the function f(n)=5n log n + 8n - 200 is in the set O(n log n) using the constants c=13 and n_0=2.

A number of useful shortcuts can be applied when using asymptotic notation. First:

O(n^{c_1})⊂O(n^{c_2}),

for any c_1<c_2. Second: For any constants a,b,c>0,

O(a)⊂O(log n)⊂O(n^b)⊂O(c^n).

These inclusion relations can be multiplied by any positive value, and they still hold. For example, multiplying by n yields:

O(n)⊂O(n log n)⊂O(n^{1+b})⊂O(nc^n).

Continuing in a long and distinguished tradition, we will abuse this notation by writing things like f_1(n)=O(f(n)) when what we really mean is f_1(n)∈O(f(n)). We will also make statements like ``the running time of this operation is O(f(n))'' when this statement should be ``the running time of this operation is a member of O(f(n)).'' These shortcuts are mainly to avoid awkward language and to make it easier to use asymptotic notation within strings of equations.

A particularly strange example of this occurs when we write statements like

T(n)=2 log n + O(1).

Again, this would be more correctly written as

T(n)≤2 log n + [some member of O(1)].

The expression O(1) also brings up another issue. Since there is no variable in this expression, it may not be clear which variable is getting arbitrarily large. Without context, there is no way to tell. In the example above, since the only variable in the rest of the equation is n, we can assume that this should be read as T(n)=2 log n + O(f(n)), where f(n)=1.

Big-Oh notation is not new or unique to computer science. It was used by the number theorist Paul Bachmann as early as 1894, and is immensely useful for describing the running times of computer algorithms. Consider the following piece of code: One execution of this method involves

- 1 assignment (int i←0),

- n+1 comparisons (i<n),

- n increments (i++),

- n array offset calculations (a[i]), and

- n indirect assignments (a[i]←i).

So we could write this running time as

T(n)=a + b(n+1) + cn + dn + en,

where a, b, c, d, and e are constants that depend on the machine running the code and represent the time to perform assignments, comparisons, increment operations, array offset calculations, and indirect assignments, respectively. However, if this expression represents the running time of two lines of code, then clearly this kind of analysis will not be tractable to complicated code or algorithms. Using big-Oh notation, the running time can be simplified to

T(n)=O(n).

Not only is this more compact, but it also gives nearly as much information. The fact that the running time depends on the constants a, b, c, d, and e in the above example means that, in general, it will not be possible to compare two running times to know which is faster without knowing the values of these constants. Even if we make the effort to determine these constants (say, through timing tests), then our conclusion will only be valid for the machine we run our tests on.

Big-Oh notation allows us to reason at a much higher level, making it possible to analyze more complicated functions. If two algorithms have the same big-Oh running time, then we won't know which is faster, and there may not be a clear winner. One may be faster on one machine, and the other may be faster on a different machine. However, if the two algorithms have demonstrably different big-Oh running times, then we can be certain that the one with the smaller running time will be faster for large enough values of n.

An example of how big-Oh notation allows us to compare two different functions is shown in Figure 1.5, which compares the rate of growth of f_1(n)=15n versus f_2(n)=2n log n. It might be that f_1(n) is the running time of a complicated linear time algorithm while f_2(n) is the running time of a considerably simpler algorithm based on the divide-and-conquer paradigm. This illustrates that, although f_1(n) is greater than f_2(n) for small values of n, the opposite is true for large values of n. Eventually f_1(n) wins out, by an increasingly wide margin. Analysis using big-Oh notation told us that this would happen, since O(n)⊂O(n log n).

Figure 1.5: Plots of 15n versus 2n log n.

In a few cases, we will use asymptotic notation on functions with more than one variable. There seems to be no standard for this, but for our purposes, the following definition is sufficient:

O(f(n_1,...,n_k))={g(n_1,...,n_k):there exists c>0, and z such that g(n_1,...,n_k)≤c·f(n_1,...,n_k) for all n_1,...,n_k such that g(n_1,...,n_k)≥z}.

This definition captures the situation we really care about: when the arguments n_1,...,n_k make g take on large values. This definition also agrees with the univariate definition of O(f(n)) when f(n) is an increasing function of n. The reader should be warned that, although this works for our purposes, other texts may treat multivariate functions and asymptotic notation differently.

## 1.5 Correctness, Time Complexity, and Space Complexity
<!-- passage ods-1.5 https://opendatastructures.org/ods-python/1_5_Correctness_Time_Comple.html -->

When studying the performance of a data structure, there are three things that matter most:

Correctness:

The data structure should correctly implement its interface.

Time complexity:

The running times of operations on the data structure should be as small as possible.

Space complexity:

The data structure should use as little memory as possible.

In this introductory text, we will take correctness as a given; we won't consider data structures that give incorrect answers to queries or don't perform updates properly. We will, however, see data structures that make an extra effort to keep space usage to a minimum. This won't usually affect the (asymptotic) running times of operations, but can make the data structures a little slower in practice.

When studying running times in the context of data structures we tend to come across three different kinds of running time guarantees:

Worst-case running times:

These are the strongest kind of running time guarantees. If a data structure operation has a worst-case running time of f(n), then one of these operations never takes longer than f(n) time.

Amortized running times:

If we say that the amortized running time of an operation in a data structure is f(n), then this means that the cost of a typical operation is at most f(n). More precisely, if a data structure has an amortized running time of f(n), then a sequence of m operations takes at most mf(n) time. Some individual operations may take more than f(n) time but the average, over the entire sequence of operations, is at most f(n).

Expected running times:

If we say that the expected running time of an operation on a data structure is f(n), this means that the actual running time is a random variable (see Section 1.3.4) and the expected value of this random variable is at most f(n). The randomization here is with respect to random choices made by the data structure.

To understand the difference between worst-case, amortized, and expected running times, it helps to consider a financial example. Consider the cost of buying a house:

1.5.0.0.1 Worst-case versus amortized cost:

Suppose that a home costs $120000. In order to buy this home, we might get a 120 month (10 year) mortgage with monthly payments of $1200 per month. In this case, the worst-case monthly cost of paying this mortgage is $1200 per month.

If we have enough cash on hand, we might choose to buy the house outright, with one payment of $120000. In this case, over a period of 10 years, the amortized monthly cost of buying this house is

$120 000 / 120 months=$1 000 per month.

This is much less than the $1200 per month we would have to pay if we took out a mortgage.

1.5.0.0.2 Worst-case versus expected cost:

Next, consider the issue of fire insurance on our $120000 home. By studying hundreds of thousands of cases, insurance companies have determined that the expected amount of fire damage caused to a home like ours is $10 per month. This is a very small number, since most homes never have fires, a few homes may have some small fires that cause a bit of smoke damage, and a tiny number of homes burn right to their foundations. Based on this information, the insurance company charges $15 per month for fire insurance.

Now it's decision time. Should we pay the $15 worst-case monthly cost for fire insurance, or should we gamble and self-insure at an expected cost of $10 per month? Clearly, the $10 per month costs less in expectation, but we have to be able to accept the possibility that the actual cost may be much higher. In the unlikely event that the entire house burns down, the actual cost will be $120000.

These financial examples also offer insight into why we sometimes settle for an amortized or expected running time over a worst-case running time. It is often possible to get a lower expected or amortized running time than a worst-case running time. At the very least, it is very often possible to get a much simpler data structure if one is willing to settle for amortized or expected running times.
