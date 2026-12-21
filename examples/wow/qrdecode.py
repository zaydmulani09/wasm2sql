import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import wow


def main():
    text = sys.stdin.read()
    grid = wow.qr_grid(text)
    img = wow.grid_png(grid, sys.argv[1] if len(sys.argv) > 1 else None)
    print("decoded with zxing-cpp: %s" % ", ".join(wow.decode_qr(img)))


if __name__ == "__main__":
    main()
