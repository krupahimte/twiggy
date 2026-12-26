"""Ends groups whose time is up, so that their members are told.

Nobody can change such a group anyway, because every change checks the time itself.
"""

import asyncio
from datetime import timedelta

import structlog

from twiggy.domain.errors import UpstreamError
from twiggy.services.group_service import GroupService

EVERY = timedelta(minutes=5)

log = structlog.stdlib.get_logger(__name__)


class GroupSweeper:
    def __init__(self, groups: GroupService, every: timedelta = EVERY) -> None:
        self.groups = groups
        self.every = every

    async def run(self) -> None:
        """Work until cancelled. Several servers may do this, as each group ends only once."""
        while True:
            try:
                if ended := await self.groups.expire():
                    log.info("groups_expired", count=ended)
            except UpstreamError:
                log.warning("group_sweeper_waiting", exc_info=True)
            except Exception:
                log.exception("group_sweeper_failed")
            await asyncio.sleep(self.every.total_seconds())
