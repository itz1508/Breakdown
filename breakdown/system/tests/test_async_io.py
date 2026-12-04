"""Tests for cancellation-safe blocking I/O adaptation."""

from __future__ import annotations

import asyncio
import threading
import time

import pytest

from breakdown.system.runtime.async_io import run_blocking_io


async def test_run_blocking_io_finishes_worker_before_propagating_cancellation() -> None:
    started = threading.Event()
    finished = threading.Event()

    def blocking_write() -> str:
        started.set()
        time.sleep(0.05)
        finished.set()
        return "written"

    task = asyncio.create_task(run_blocking_io(blocking_write))
    assert await asyncio.to_thread(started.wait, 1.0)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert finished.is_set()
