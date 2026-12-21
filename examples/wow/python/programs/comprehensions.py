evens = [x for x in range(20) if x % 2 == 0]
squares = {x: x * x for x in evens[:5]}
words = sorted({w.lower() for w in "the quick brown fox jumps over the lazy dog The".split()})
print(evens)
print(sorted(squares.items()))
print(words)
print([(x, y) for x in range(3) for y in range(3) if x != y])
print(max(words, key=len), min(evens), sum(squares.values()))
