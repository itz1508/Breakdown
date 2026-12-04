"""Async adapters for blocking I/O with cancellation-safe completion."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import ParamSpec, TypeVar

_P = ParamSpec("_P")
_T = TypeVar("_T")


async def run_blocking_io(
    function: Callable[_P, _T],
    /,
    *args: _P.args,
    **kwargs: _P.kwargs,
) -> _T:
    """Run blocking I/O in a thread and wait for it before propagating cancellation.

    Cancelling asyncio.to_thread does not stop the worker thread. For operations
    with side effects (writes, store updates, lock cleanup), returning immediately
    would allow that worker to mutate state after its caller has already handled
    cancellation. Shield the worker and defer cancellation until it has completed.
    """
    worker = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    cancelled = False

    while True:
        try:
            result = await asyncio.shield(worker)
        except asyncio.CancelledError:
            if worker.done():
                if worker.cancelled():
                    raise
                cancelled = True
                break
            cancelled = True
        except Exception:
            if cancelled:
                raise asyncio.CancelledError from None
            raise
        else:
            if cancelled:
                raise asyncio.CancelledError
            return result

    # The worker is already complete. Consume its result/exception before
    # propagating the caller's cancellation.
    try:
        worker.result()
    except Exception:
        pass
    raise asyncio.CancelledError
