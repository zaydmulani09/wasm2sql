class Vector:
    def __init__(self, x, y):
        self.x = x
        self.y = y

    def __add__(self, other):
        return Vector(self.x + other.x, self.y + other.y)

    def dot(self, other):
        return self.x * other.x + self.y * other.y

    def __repr__(self):
        return "Vector(%d, %d)" % (self.x, self.y)


class Counter:
    count = 0

    def tick(self):
        Counter.count += 1
        return self


a = Vector(3, 4)
b = Vector(-1, 2)
print(a + b, a.dot(b))
c = Counter()
c.tick().tick().tick()
print("ticks:", Counter.count, isinstance(c, Counter))
