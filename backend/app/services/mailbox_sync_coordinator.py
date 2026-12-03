"""Per-mailbox single-flight coordinator for Gmail synchronisation.

Why this exists: Pub/Sub may deliver the same Gmail notification many times and
concurrently, and the periodic poller targets the same mailboxes. Serialising
them with ``SELECT ... FOR UPDATE`` held a Postgres row lock *and* a pooled
connection for the whole duration of the Gmail HTTP calls, which starved the pool
shared with the telephony webhooks.

Here the serialisation lives in process memory instead: at most one sync runs per
mailbox; further requests only flip a ``dirty`` flag (coalescing) and the running
sync loops once more, so no notification is lost and no DB resource is held while
waiting. A global semaphore bounds how many mailboxes sync at the same time.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)


@dataclass
class _Slot:
    dirty: bool = False
    tags: set[str] = field(default_factory=set)


@dataclass
class SyncOutcome:
    coalesced: bool
    imported: int = 0
    tags: frozenset[str] = frozenset()


class MailboxSyncCoordinator:
    def __init__(self, max_concurrent: int = 2) -> None:
        self._max_concurrent = max(1, max_concurrent)
        self._semaphore: asyncio.Semaphore | None = None
        self._running: dict[str, _Slot] = {}

    def _sem(self) -> asyncio.Semaphore:
        # Created lazily so it binds to the running loop.
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self._max_concurrent)
        return self._semaphore

    def is_running(self, mailbox_id: str) -> bool:
        return mailbox_id in self._running

    async def run(
        self,
        mailbox_id: str,
        work: Callable[[], Awaitable[int]],
        tag: str | None = None,
    ) -> SyncOutcome:
        """Run ``work`` unless a sync for this mailbox is already in flight.

        When one is, the request is coalesced: the leader runs ``work`` again once
        it finishes and reports ``tag`` among the tags it covered. The leader's
        outcome lists every tag it served, so callers can mark their events done.
        """
        slot = self._running.get(mailbox_id)
        if slot is not None:
            slot.dirty = True
            if tag:
                slot.tags.add(tag)
            return SyncOutcome(coalesced=True)
        slot = _Slot()
        if tag:
            slot.tags.add(tag)
        self._running[mailbox_id] = slot
        imported = 0
        served: set[str] = set()
        try:
            while True:
                slot.dirty = False
                served |= slot.tags
                async with self._sem():
                    imported += await work()
                if not slot.dirty:
                    break
        finally:
            # Also reached on CancelledError, so a cancelled task never leaves
            # the mailbox permanently marked as syncing.
            self._running.pop(mailbox_id, None)
        return SyncOutcome(coalesced=False, imported=imported, tags=frozenset(served | slot.tags))
