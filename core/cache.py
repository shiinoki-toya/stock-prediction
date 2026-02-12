"""In-memory cache with TTL for dashboard and analysis data."""
import time
from typing import Any, Optional
from loguru import logger


class DashboardCache:
    """Simple TTL-based memory cache."""

    def __init__(self, ttl: int = 3600):
        self.ttl = ttl
        self._cache = {}

    def get(self, key: str) -> Optional[Any]:
        entry = self._cache.get(key)
        if entry and time.time() - entry['ts'] < self.ttl:
            return entry['data']
        return None

    def set(self, key: str, data: Any):
        self._cache[key] = {'data': data, 'ts': time.time()}

    def clear(self):
        self._cache.clear()
        logger.info("Cache cleared")


# Global instance (1 hour TTL for dashboard, shared across commands)
cache = DashboardCache(ttl=3600)
