"""Geometry and active-running-time helpers for Mouse Interaction Automator."""

from bisect import bisect_right
from itertools import pairwise
import random
import threading
import time


def _clip_rectangle(rectangle, width, height):
    x1, y1, x2, y2 = rectangle
    left = max(1, min(x1, x2))
    top = max(1, min(y1, y2))
    right = min(width - 1, max(x1, x2) + 1)
    bottom = min(height - 1, max(y1, y2) + 1)
    if left >= right or top >= bottom:
        return None
    return (left, top, right, bottom)


def _merge_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _subtract_intervals(allowed, excluded):
    for start, end in allowed:
        cursor = start
        for blocked_start, blocked_end in excluded:
            if blocked_end <= cursor:
                continue
            if blocked_start >= end:
                break
            if blocked_start > cursor:
                yield (cursor, min(blocked_start, end))
            cursor = max(cursor, blocked_end)
            if cursor >= end:
                break
        if cursor < end:
            yield (cursor, end)


class AllowedPositions:
    """Sample uniformly from the union of screen rectangles minus exclusions."""

    def __init__(self, regions, exclusions, screen_size):
        width, height = screen_size
        allowed = [area for r in regions if (area := _clip_rectangle(r, width, height))]
        blocked = [area for r in exclusions if (area := _clip_rectangle(r, width, height))]
        if not allowed:
            raise ValueError("Add at least one valid click region first.")

        x_edges = sorted({edge for left, _, right, _ in allowed + blocked for edge in (left, right)})
        self.tiles = []
        self.cumulative = []
        total = 0
        for left, right in pairwise(x_edges):
            y_allowed = _merge_intervals((top, bottom) for xl, top, xr, bottom in allowed if xl <= left < xr)
            if not y_allowed:
                continue
            y_blocked = _merge_intervals((top, bottom) for xl, top, xr, bottom in blocked if xl <= left < xr)
            for top, bottom in _subtract_intervals(y_allowed, y_blocked):
                pixels = (right - left) * (bottom - top)
                if pixels <= 0:
                    continue
                self.tiles.append((left, top, right, bottom))
                total += pixels
                self.cumulative.append(total)
        self.total_points = total
        if not total:
            raise ValueError("Exclusion zones cover every click position. Leave at least one valid position.")

    def sample(self, rng=None):
        rng = rng or random
        slot = rng.randrange(self.total_points)
        index = bisect_right(self.cumulative, slot)
        start = self.cumulative[index - 1] if index else 0
        left, top, right, _ = self.tiles[index]
        offset = slot - start
        width = right - left
        return left + offset % width, top + offset // width


def choose_scroll_steps(amount, rng=None):
    """Return zero for a disabled scroll, otherwise a signed step count."""
    rng = rng or random
    steps = rng.randint(*amount)
    return steps * rng.choice((-1, 1)) if steps else 0


class ActiveTimer:
    """Track elapsed running time, excluding time spent paused."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.seconds_left = None
        self.started_at = None

    def begin(self, seconds):
        with self.lock:
            self.seconds_left = float(seconds) if seconds is not None else None
            self.started_at = self.clock() if seconds is not None else None

    def pause(self):
        with self.lock:
            if self.seconds_left is not None and self.started_at is not None:
                self.seconds_left = max(0.0, self.seconds_left - (self.clock() - self.started_at))
                self.started_at = None

    def resume(self):
        with self.lock:
            if self.seconds_left is not None and self.started_at is None:
                self.started_at = self.clock()

    def remaining(self):
        with self.lock:
            if self.seconds_left is None:
                return None
            if self.started_at is None:
                return self.seconds_left
            return max(0.0, self.seconds_left - (self.clock() - self.started_at))
