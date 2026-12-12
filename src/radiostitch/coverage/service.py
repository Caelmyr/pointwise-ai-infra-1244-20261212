"""Store worker completions and expose both missing ranges and their owners."""
from ..database import DomainError
from ..layout.contracts import Interval, object_list
from .contracts import Completion, Readiness
from .windows import gaps, union


def install(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS covered (
        scan TEXT NOT NULL REFERENCES scans (name),
        band TEXT NOT NULL, worker TEXT NOT NULL,
        first_tick INTEGER NOT NULL, last_tick INTEGER NOT NULL,
        CHECK (first_tick < last_tick),
        PRIMARY KEY (scan, band, worker, first_tick)
    ) WITHOUT ROWID''')
    connection.execute('''CREATE INDEX IF NOT EXISTS covered_by_clock
        ON covered (scan, band, first_tick, last_tick)''')


def _worker_windows(connection, scan, band, worker, interval):
    rows = connection.execute('''SELECT first_tick, last_tick FROM covered
        WHERE scan = ? AND band = ? AND worker = ?
        AND last_tick >= ? AND first_tick <= ? ORDER BY first_tick''',
                              (scan, band, worker, interval.start, interval.end))
    return tuple(Interval(row['first_tick'], row['last_tick']) for row in rows)


def _absorb(connection, scan, completion):
    worker, band = completion.worker, completion.band
    existing = _worker_windows(connection, scan, band, worker, completion.interval)
    (merged,) = union((*existing, completion.interval))
    if existing == (merged,):
        return False
    connection.executemany('''DELETE FROM covered
        WHERE scan = ? AND band = ? AND worker = ? AND first_tick = ?''',
                           ((scan, band, worker, interval.start) for interval in existing))
    connection.execute('INSERT INTO covered VALUES (?, ?, ?, ?, ?)',
                       (scan, band, worker, merged.start, merged.end))
    return True


def record(connection, scan, payload):
    completions = [Completion.from_payload(scan, item)
                   for item in object_list(payload.get('spans'), 'spans')]
    if not completions:
        raise DomainError('a coverage report needs at least one span')
    return {'expanded': sum(_absorb(connection, scan.name, item) for item in completions),
            'bands': sorted({item.band for item in completions})}


def inspect(connection, scan, bands=None):
    selected = set(bands) if bands is not None else {band.name for band in scan.bands}
    reports = {}
    for band in sorted(selected):
        scan.band_name(band)
        rows = tuple(connection.execute('''SELECT worker, first_tick, last_tick FROM covered
            WHERE scan = ? AND band = ? ORDER BY first_tick''', (scan.name, band)))
        covered = union(Interval(row['first_tick'], row['last_tick']) for row in rows)
        workers = tuple(sorted({row['worker'] for row in rows}))
        reports[band] = Readiness(band, covered, gaps(scan.clock, covered), workers)
    return reports


def require_complete(connection, scan, bands):
    for name, report in inspect(connection, scan, bands).items():
        if not report.complete:
            pending = ', '.join(f'[{window.start},{window.end})' for window in report.missing)
            raise DomainError(f'band {name} is missing worker coverage at {pending}', 409)


def worker_clock(connection, scan, band, window):
    from .windows import clip, ownership, share_by_worker

    scan.band_name(band)
    workers = {}
    for row in connection.execute('''SELECT worker, first_tick, last_tick FROM covered
        WHERE scan = ? AND band = ? AND first_tick < ? AND last_tick > ?
        ORDER BY worker, first_tick''', (scan.name, band, window.end, window.start)):
        selected = clip(Interval(row['first_tick'], row['last_tick']), window)
        workers.setdefault(row['worker'], []).append(selected)
    segments = ownership(workers)
    covered = union(interval for spans in workers.values() for interval in spans)
    tail = gaps(window, covered)
    accounting = share_by_worker(segments)
    return {'band': band, **window.payload(), 'segments': segments,
            'missing': [segment.payload() for segment in tail], 'worker_share': accounting,
            'ticks_by_worker': {worker: entry['total'] for worker, entry in accounting.items()}}
