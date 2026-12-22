"""A fixed-window-per-key rate limiter in memory, with bounded growth."""
import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self, max_keys=20000, sweep_every=512, clock=time.monotonic):
        self.buckets = {}  # key -> (window, deque of hit times)
        self.max_keys = max_keys
        self.sweep_every = sweep_every
        self.clock = clock
        self.calls = 0
        self.lock = threading.Lock()

    def allow(self, key, n, window):
        """True and counts the hit if fewer than n hits fall in the last `window` seconds, else False."""
        with self.lock:
            now = self.clock()
            self.calls += 1
            if self.calls % self.sweep_every == 0 or len(self.buckets) > self.max_keys:
                self._sweep(now)
            _, q = self.buckets.setdefault(key, (window, deque()))
            while q and q[0] < now - window:
                q.popleft()
            if len(q) >= n:
                return False
            q.append(now)
            return True

    def refund(self, key):
        """Give back the most recent hit on `key` (a request that was turned away before it did any work)."""
        with self.lock:
            if key in self.buckets and self.buckets[key][1]:
                self.buckets[key][1].pop()

    def _sweep(self, now):
        for k in [k for k, (w, q) in self.buckets.items() if not q or q[-1] < now - w]:
            del self.buckets[k]
        if len(self.buckets) > self.max_keys:  # still too many live keys: forget the ones quiet the longest
            order = sorted(self.buckets, key=lambda k: self.buckets[k][1][-1])
            for k in order[:len(order) - self.max_keys // 2]:
                del self.buckets[k]

    def __len__(self):
        return len(self.buckets)
