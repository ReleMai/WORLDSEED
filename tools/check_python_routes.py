"""Isolated interpreter diagnostic. No WORLDSEED, native worker or display imports.

Run with -I -S -B -X faulthandler. Each queue entry and distance is an
integer. A uniform four-neighbor grid has an exact Manhattan distance.
"""
import heapq
import sys


def distances(side):
    queue = [(0, 0, 0, 0)]
    best = {(0, 0): 0}
    while queue:
        _, cost, y, x = heapq.heappop(queue)
        if cost != best.get((x, y)):
            continue
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < side and 0 <= ny < side):
                continue
            candidate = cost + 13
            nxt = (nx, ny)
            if candidate >= best.get(nxt, 10**18):
                continue
            best[nxt] = candidate
            heuristic = (2 * side - nx - ny) * 8
            heapq.heappush(queue, (candidate + heuristic, candidate, ny, nx))
    return best


def main():
    if not (sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Run with -I -S -B -X faulthandler")
    print(sys.version, flush=True)
    side = 128
    expected = {(x, y): (x + y) * 13 for x in range(side) for y in range(side)}
    for iteration in range(128):
        if distances(side) != expected:
            raise AssertionError(f"Incorrect grid at iteration {iteration}")
    print("128 grids matched exactly")


if __name__ == "__main__":
    main()
