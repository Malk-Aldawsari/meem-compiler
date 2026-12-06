# الوحدة `collections`

**مولَّدة** من تعليقات الشرح في `stdlib/collections.me` (`meem --list-module collections --json`). تُستورد بـ`import collections`
وتُستدعى دوالها `collections.fn(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `stack_of`

**التوقيع:** `stack_of(items list[T])` ← `Stack[T]`

A stack from items (and for an empty one pass an empty list with its type written:
`items list[i64] = []`).
The item type is inferred from the list, so it is not written explicitly.

```ميم
import collections
print(stack_len(stack_of([1, 2, 3])))
```

```الناتج
3
```

## `queue_of`

**التوقيع:** `queue_of(items list[T])` ← `Queue[T]`

A queue from items, the first of them the front of the queue.

```ميم
import collections
print(queue_len(queue_of([1, 2])))
```

```الناتج
2
```

## `set_of`

**التوقيع:** `set_of(items list[T])` ← `Set[T]`

A set from the items of a list (a repeat is merged). It requires that T implement Hashable.

```ميم
import collections
print(set_len(set_of([3, 1, 3])))
```

```الناتج
2
```

## `push`

**التوقيع:** `push(s pointer[Stack[T]], item T)` ← `void`

Puts `item` on top of the stack.
usage: s = new(stack_of([1]))  then  push(s, 2)  and its top becomes 2

## `pop`

**التوقيع:** `pop(s pointer[Stack[T]])` ← `T?`

Takes the top of the stack and returns it, or nil when the stack is empty.
usage: s = new(stack_of([1, 2]))  then  pop(s)   (and  if err != nil:  then use -1)  gives 2

## `top`

**التوقيع:** `top(s Stack[T])` ← `T?`

The top of the stack without taking it, or nil.

```ميم
import collections
print(value, err = top(stack_of([1, 2, 3])))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0138] example.me:2:7 - the variable 'value' is not defined in this scope
   2 | print(value, err = top(stack_of([1, 2, 3])))
     |       ^~~~~
  hint: make sure the variable is defined (by assigning a value to it) before it is used, and that its name is spelled right.
```

## `stack_len`

**التوقيع:** `stack_len(s Stack[T])` ← `i64`

How many items the stack holds.

```ميم
import collections
print(collections.stack_len(stack_of([5])))
```

```الناتج
1
```

## `free_stack`

**التوقيع:** `free_stack(s Stack[T])` ← `void`

Returns the stack's memory to the default allocator: it frees the list of items, so the stack is
not used after it.
usage: s = stack_of([1, 2])  then  free_stack(s)  (and for one from `new`: free_stack(deref(s)) then free(s))

## `push_back`

**التوقيع:** `push_back(q pointer[Queue[T]], item T)` ← `void`

Puts `item` at the back of the queue.
usage: q = new(queue_of([1]))  then  push_back(q, 2)  and its back becomes 2

## `pop_front`

**التوقيع:** `pop_front(q pointer[Queue[T]])` ← `T?`

Takes the front of the queue and returns it, or nil when the queue is empty.
usage: q = new(queue_of([1, 2]))  then  pop_front(q)   (and  if err != nil:  then use -1)  gives 1

## `queue_len`

**التوقيع:** `queue_len(q Queue[T])` ← `i64`

How many items the queue holds.

```ميم
import collections
print(collections.queue_len(queue_of([5, 6])))
```

```الناتج
2
```

## `free_queue`

**التوقيع:** `free_queue(q Queue[T])` ← `void`

Returns the queue's memory to the default allocator: it frees the list of items, so the queue is
not used after it.
usage: q = queue_of([1, 2])  then  free_queue(q)

## `set_add`

**التوقيع:** `set_add(s pointer[Set[T]], item T)` ← `void`

Adds `item` to the set (what is already there is not repeated).
usage: s = new(set_of([1]))  then  set_add(s, 2)  and its length becomes 2

## `set_has`

**التوقيع:** `set_has(s Set[T], item T)` ← `bool`

Is `item` in the set?

```ميم
import collections
print(collections.set_has(set_of([1, 2]), 2))
```

```الناتج
true
```

## `set_remove`

**التوقيع:** `set_remove(s pointer[Set[T]], item T)` ← `bool`

Removes `item` if it is there; returns whether it was.
usage: s = new(set_of([1]))  then  set_remove(s, 1)  gives true

## `set_len`

**التوقيع:** `set_len(s Set[T])` ← `i64`

How many items the set holds.

```ميم
import collections
print(collections.set_len(set_of([1, 1])))
```

```الناتج
1
```

## `free_set`

**التوقيع:** `free_set(s Set[T])` ← `void`

Returns the set's memory to the default allocator: it frees its table, so the set is not used
after it.
usage: s = set_of([1, 2])  then  free_set(s)

## `Stack` (struct)

`items list[T]`

Stack: last in, first out. Its items are a list, and its last item is the top of the stack.

## `Queue` (struct)

`items list[T]`

Queue: first in, first out. It is taken from the front with pop_front.

## `Set` (struct)

`table map[T, bool]`

Set: membership without repetition, over map[T, bool], so T's hash and equality are the map's.
