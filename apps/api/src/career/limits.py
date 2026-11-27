import threading
import time
from collections import OrderedDict

from career.models import Entity, now
from career.service import DomainError, Service


class IngressLimiter:
    """Bounded per-instance unauthenticated admission guard; never trusts forwarded headers."""

    def __init__(self, limit: int = 120):
        self.limit = limit
        self.entries: OrderedDict = OrderedDict()
        self.lock = threading.Lock()

    def allow(self, address: str) -> bool:
        period = int(time.monotonic() // 60)
        with self.lock:
            old_period, count = self.entries.pop(address, (period, 0))
            count = count if old_period == period else 0
            if len(self.entries) >= 10000:
                self.entries.popitem(last=False)
            self.entries[address] = (period, count + 1)
            return count < self.limit


def consume_request(service: Service):
    """One transactional tenant bucket shared by every API instance."""
    key = "control/request_rate"
    stamp = now()
    period = int(stamp.timestamp() // 60)

    def apply(rows):
        old = rows[key]
        count = old.data["count"] if old and old.data.get("period") == period else 0
        if count >= service.settings.requests_per_minute:
            raise DomainError("RATE_LIMIT", "Rate limit exceeded")
        return {key: Entity(id="request_rate", data={"period": period, "count": count + 1})}

    service.repo.transact(service.p, [key], apply)
