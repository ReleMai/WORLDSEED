from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from time import perf_counter
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import ChunkKey
from worldseed.world.generator import WorldGenerator

SEED = b"benchmark-seed"


def benchmark_keys():
    return (ChunkKey(i - 50, (i * 37) % 41 - 20) for i in range(100))


if __name__ == "__main__":
    registry = ContentRegistry.load(DATA_DIR)
    gen = WorldGenerator(SEED, registry)
    start = perf_counter()
    for count, key in enumerate(benchmark_keys(), 1):
        gen.generate_chunk(key)
    elapsed = perf_counter() - start
    print(f"Generated {count} chunks in {elapsed:.3f}s ({elapsed / count * 1000:.2f} ms/chunk)")
