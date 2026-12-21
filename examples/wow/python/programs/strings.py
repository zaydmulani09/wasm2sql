name = "SQLite"
for i, word in enumerate(["one", "query", "Python"]):
    print(f"{i}: {word:>8} | {word.upper():<8}| {len(word)}")
print("{} runs inside {}".format("MicroPython", name))
print("%s has %d letters, %05d padded" % (name, len(name), 42))
print("-".join(reversed("abc")), "abc" * 3, "SQL" in "MySQL")
print(", ".join(str(n) for n in [3, 1, 4, 1, 5, 9]))
