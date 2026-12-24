import asyncio
import logging
from collections import OrderedDict
from typing import Any

logger = logging.getLogger(__name__)

# In-memory pub/sub for per-job SSE event broadcast.
# Maps job_id -> asyncio.Queue
#
# LIMITATION: This in-memory pub/sub only works correctly when this FastAPI
# service runs as a SINGLE instance/replica. If multiple replicas are deployed,
# an SSE connection landing on instance A would never see events published by
# a background task running on instance B. Do NOT scale beyond one replica
# without adding a shared pub/sub broker (Redis, etc.).
_subscriptions: dict[str, list[asyncio.Queue]] = {}

# Terminal events kept for late subscribers: a browser that (re)connects after
# a stage already finished would otherwise wait forever, since publish() only
# reaches queues that exist at that instant. Bounded FIFO — job_ids are unique
# per simulator stage and jobs finish in ~1 min, so 100 entries is ample.
_MAX_TERMINAL_EVENTS = 100
_terminal_events: OrderedDict[str, dict[str, Any]] = OrderedDict()


def subscribe(job_id: str) -> asyncio.Queue:
    queue: asyncio.Queue = asyncio.Queue()
    if job_id not in _subscriptions:
        _subscriptions[job_id] = []
    _subscriptions[job_id].append(queue)
    return queue


def publish(job_id: str, event: dict[str, Any]) -> None:
    if event.get("status") in ("done", "failed"):
        _terminal_events[job_id] = event
        _terminal_events.move_to_end(job_id)
        while len(_terminal_events) > _MAX_TERMINAL_EVENTS:
            _terminal_events.popitem(last=False)
    queues = _subscriptions.get(job_id, [])
    for q in queues:
        q.put_nowait(event)


def get_terminal_event(job_id: str) -> dict[str, Any] | None:
    return _terminal_events.get(job_id)


def unsubscribe(job_id: str, queue: asyncio.Queue) -> None:
    queues = _subscriptions.get(job_id, [])
    if queue in queues:
        queues.remove(queue)
    if not _subscriptions.get(job_id):
        _subscriptions.pop(job_id, None)


def cleanup(job_id: str) -> None:
    _subscriptions.pop(job_id, None)
