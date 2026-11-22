# الوحدة `collections`

**مولَّدة** من تعليقات الشرح في `stdlib/collections.meem` (`meem --list-module collections --json`). تُستورد بـ`import collections`
وتُستدعى دوالها `collections.دالة(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `stack_of`

**التوقيع:** `stack_of(items list[T])` ← `Stack[T]`

A stack from items (and for an empty one pass an empty list with its type written:
`items list[i64] = []`).
The item type is inferred from the list, so it is not written explicitly.

```ميم
استورد collections
print(stack_len(stack_of([1, 2, 3])))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد collections
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `queue_of`

**التوقيع:** `queue_of(items list[T])` ← `Queue[T]`

A queue from items, the first of them the front of the queue.

```ميم
استورد collections
print(queue_len(queue_of([1, 2])))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد collections
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `set_of`

**التوقيع:** `set_of(items list[T])` ← `Set[T]`

A set from the items of a list (a repeat is merged). It requires that T implement Hashable.

```ميم
استورد collections
print(set_len(set_of([3, 1, 3])))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد collections
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `push`

**التوقيع:** `push(s pointer[Stack[T]], item T)` ← `void`

Puts `item` on top of the stack.
usage: s = new(stack_of([1]))  then  push(s, 2)  and its top becomes 2

## `pop`

**التوقيع:** `pop(s pointer[Stack[T]])` ← `T?`

Takes the top of the stack and returns it, or nil when the stack is empty.
usage: s = new(stack_of([1, 2]))  then  pop(s) iferr -1  gives 2

## `top`

**التوقيع:** `top(s Stack[T])` ← `T?`

The top of the stack without taking it, or nil.

```ميم
استورد collections
print(collections.top(stack_of([1, 2, 3])) iferr -1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد collections
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `stack_len`

**التوقيع:** `stack_len(s Stack[T])` ← `i64`

How many items the stack holds.

```ميم
استورد collections
print(collections.stack_len(stack_of([5])))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد collections
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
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
usage: q = new(queue_of([1, 2]))  then  pop_front(q) iferr -1  gives 1

## `queue_len`

**التوقيع:** `queue_len(q Queue[T])` ← `i64`

How many items the queue holds.

```ميم
استورد collections
print(collections.queue_len(queue_of([5, 6])))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد collections
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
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
استورد collections
print(collections.set_has(set_of([1, 2]), 2))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد collections
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `set_remove`

**التوقيع:** `set_remove(s pointer[Set[T]], item T)` ← `bool`

Removes `item` if it is there; returns whether it was.
usage: s = new(set_of([1]))  then  set_remove(s, 1)  gives true

## `set_len`

**التوقيع:** `set_len(s Set[T])` ← `i64`

How many items the set holds.

```ميم
استورد collections
print(collections.set_len(set_of([1, 1])))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد collections
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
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
