"""Bounded, synchronous transport shared by the standalone Blood experiments."""
from __future__ import annotations

from contextlib import contextmanager
import multiprocessing
from multiprocessing.connection import Connection


def receive(pipe: Connection, size: int) -> bytes:
    if not pipe.poll(5):
        raise TimeoutError("Blood worker did not respond within five seconds")
    try:
        reply = pipe.recv_bytes(size)
    except (OSError, EOFError) as exc:
        raise RuntimeError("Blood worker exited or exceeded the response limit") from exc
    if len(reply) != size:
        raise ValueError("incomplete Blood worker reply")
    return reply


@contextmanager
def worker_pipe(serve, expected_export: bytes):
    """Run one native call at a time. A failed experiment never retries as Python."""
    context = multiprocessing.get_context("spawn")
    host, child = context.Pipe()
    process = context.Process(target=serve, args=(child,))
    process.start()
    child.close()
    try:
        if receive(host, len(expected_export)) != expected_export:
            raise RuntimeError("unexpected Blood worker ABI")
        yield host
    finally:
        host.close()
        process.join(1)
        if process.is_alive():
            process.kill()
            process.join()
        process.close()
