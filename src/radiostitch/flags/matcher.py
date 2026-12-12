"""An interval index for antenna masks, accepting overlapping sign-offs."""
from bisect import bisect_right
from collections import defaultdict

from ..layout.contracts import Interval


class Exclusions:
    def __init__(self, notices, band):
        windows = defaultdict(list)
        for notice in notices:
            if band in notice.bands:
                windows[notice.antenna].append(notice.window)
        self._ranges = {}
        self._starts = {}
        for antenna, intervals in windows.items():
            merged = []
            for current in sorted(intervals):
                if merged and current.start <= merged[-1].end:
                    previous = merged[-1]
                    merged[-1] = Interval(previous.start, max(previous.end, current.end))
                else:
                    merged.append(current)
            self._ranges[antenna] = tuple(merged)
            self._starts[antenna] = tuple(interval.start for interval in merged)

    def contains(self, antenna, tick):
        starts = self._starts.get(antenna, ())
        index = bisect_right(starts, tick) - 1
        return index >= 0 and tick < self._ranges[antenna][index].end

    def matches(self, cell):
        return self.contains(cell.first, cell.tick) or self.contains(cell.second, cell.tick)

    def describe(self):
        return {antenna: [window.payload() for window in intervals]
                for antenna, intervals in sorted(self._ranges.items())}


def scopes_at(notices, tick, antennas):
    """The interval index answers membership; this view names its sign-offs."""
    relevant = {antenna: [] for antenna in antennas}
    for notice in notices:
        if notice.antenna in relevant and notice.window.contains(tick):
            relevant[notice.antenna].append(notice.notice)
    return relevant
