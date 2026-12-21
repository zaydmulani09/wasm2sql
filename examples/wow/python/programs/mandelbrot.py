def mandelbrot(w, h, n):
    shades = [c for c in ".:-=+*#%@"]
    for y in range(h):
        ci = y * 2400 // (h - 1) - 1200
        row = []
        for x in range(w):
            cr = x * 3000 // (w - 1) - 2100
            zr = zi = 0
            i = 0
            while i < n and zr * zr + zi * zi < 4000000:
                t = (zr * zr - zi * zi) // 1000 + cr
                zi = 2 * zr * zi // 1000 + ci
                zr = t
                i += 1
            row.append(" " if i == n else shades[i % len(shades)])
        print("".join(row))


mandelbrot(36, 13, 16)
