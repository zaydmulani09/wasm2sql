def parse(s):
    try:
        return int(s)
    except ValueError:
        return None


class Oops(Exception):
    pass


print([parse(s) for s in ["12", "x", "7"]])
try:
    {}["missing"]
except KeyError:
    print("KeyError caught")
try:
    raise Oops("custom error")
except Oops as e:
    print("caught", type(e).__name__, e)
finally:
    print("finally runs")
try:
    [1, 2, 3][10]
except IndexError as e:
    print("IndexError:", e)
print("done")
