memo = {0: 0, 1: 1}


def fib(n):
    if n not in memo:
        memo[n] = fib(n - 1) + fib(n - 2)
    return memo[n]


print([fib(i) for i in range(15)])
print("fib(80) =", fib(80))
print("fib(80) has", len(str(fib(80))), "digits")
