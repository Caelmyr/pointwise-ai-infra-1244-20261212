"""Clock union and uncovered gaps; complexity depends on spans, not ticks."""
from ..layout.contracts import Interval


def union(intervals):
    merged = []
    for interval in sorted(intervals):
        if not merged or interval.start > merged[-1].end:
            merged.append(interval)
        elif interval.end > merged[-1].end:
            merged[-1] = Interval(merged[-1].start, interval.end)
    return tuple(merged)


def gaps(window, covered):
    position = window.start
    missing = []
    for interval in covered:
        if position < interval.start:
            missing.append(Interval(position, interval.start))
        position = interval.end
    if position < window.end:
        missing.append(Interval(position, window.end))
    return tuple(missing)


def ownership(workers):
    """Split the clock only where the set of reporting workers changes."""
    boundaries = {}
    for worker, intervals in workers.items():
        for interval in intervals:
            boundaries.setdefault(interval.start, (set(), set()))[0].add(worker)
            boundaries.setdefault(interval.end, (set(), set()))[1].add(worker)
    result = []
    active = set()
    last = None
    for tick, (arriving, leaving) in sorted(boundaries.items()):
        if active:
            result.append({'start': last, 'end': tick, 'workers': sorted(active)})
        active.difference_update(leaving)
        active.update(arriving)
        last = tick
    return result


def share_by_worker(segments):
    """Three measures for handoff: exclusive clock ticks, shared ticks, and total."""
    result = {}
    for segment in segments:
        workers = segment['workers']
        ticks = segment['end'] - segment['start']
        for worker in workers:
            counts = result.setdefault(worker, {'exclusive': 0, 'shared': 0, 'total': 0})
            counts['exclusive' if len(workers) == 1 else 'shared'] += ticks
            counts['total'] += ticks
    return result


def clip(interval, window):
    first = max(interval.start, window.start)
    last = min(interval.end, window.end)
    return Interval(first, last) if first < last else None
