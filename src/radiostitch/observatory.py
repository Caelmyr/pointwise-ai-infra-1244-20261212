"""A portable observing script and reproducible field probes."""
import hashlib
import json
import math
import random
from time import perf_counter
import tracemalloc

from .console import dispatch, initialize
from .database import connect, DomainError


def sample(band, tick, first, second, real, imag, weight, revision=0, valid=True):
    return dict(band=band, tick=tick, first=first, second=second, real=real, imag=imag,
                weight=weight, revision=revision, valid=valid)


def plan(name='mosaic', ticks=3, bands=('low', 'mid', 'high')):
    start_hz = 1_300_000_000
    return {'scan': name, 'start': 0, 'end': ticks, 'antennas': ['a', 'b', 'c'],
            'bands': [{'name': band, 'lower_hz': start_hz + index * 100000,
                       'upper_hz': start_hz + (index + 1) * 100000}
                      for index, band in enumerate(bands)]}


def mosaic():
    return [sample('low', 0, 'a', 'c', 10, -2, 2), sample('low', 1, 'a', 'b', 4, 2, 3),
            sample('low', 2, 'c', 'a', -2, -4, 1), sample('high', 1, 'a', 'b', 8, 6, 2),
            sample('high', 2, 'b', 'c', 2, 0, 1), sample('mid', 1, 'a', 'b', 17, 1, 1),
            sample('mid', 2, 'b', 'c', 17, 1, 1)]


def missing_antenna():
    return {'notice': 'flag-frame-1', 'antenna': 'a', 'bands': ['low', 'mid'],
            'start': 1, 'end': 2, 'reason': 'independent antenna clock report'}


def _mosaic_script(connection, include_flag):
    def operate(command, **payload):
        return dispatch(connection, command, {'scan': 'mosaic', **payload})

    operate('register', **plan())
    rows = mosaic()
    operate('ingest', samples=rows[2:]+rows[:1])
    operate('ingest', samples=rows[:2])
    operate('cover', spans=[{'band': band, 'start': start, 'end': end, 'worker': worker}
                            for band in ('low', 'mid', 'high')
                            for start, end, worker in [(2, 3, 'trail'), (0, 2, 'lead')]])
    released = operate('release', bands=['low', 'mid', 'high'])
    images = {}
    for ticket, bands in [('joint', ['low', 'high']), ('clean', ['high']), ('pending', ['mid', 'high'])]:
        receipt = operate('claim', ticket=ticket, bands=bands, imager='map-room')
        if ticket != 'pending':
            bundle = operate('bundle', ticket=ticket, imager='map-room')
            checksum = hashlib.sha256(json.dumps(bundle['products'], sort_keys=True).encode()).hexdigest()
            receipt = operate('commit-image', ticket=ticket, imager='map-room',
                              artifact=f'{ticket}.tile', sha256=checksum)
        images[ticket] = receipt
    result = {'released': released, 'images': images}
    if include_flag:
        result['flag'] = operate('flag', **missing_antenna())
        result['comparison'] = {band: operate('compare', band=band) for band in released}
        result['preview'] = operate('preview')
        result['archive'] = operate('summary')
    return result


def demo(path, *, include_flag=False):
    with connect(path) as connection:
        initialize(connection)
        return _mosaic_script(connection, include_flag)


def _worker_data(size):
    return [sample('low', tick, 'b', 'a', (-1)**tick * 10**16 + tick, tick - 5,
                   tick % 7 + 1, valid=tick % 17 != 0) for tick in range(size)]


def _workload(connection, size):
    dispatch(connection, 'register', plan('drift', size, ('low',)))
    rows = _worker_data(size)
    dispatch(connection, 'ingest', {'scan': 'drift', 'samples': rows})
    return dispatch(connection, 'preview', {'scan': 'drift'})['low']


def bench(size, rounds):
    timings = []
    tracemalloc.start()
    try:
        for _ in range(rounds):
            with connect(':memory:') as connection:
                initialize(connection)
                start = perf_counter()
                product = _workload(connection, size)
                timings.append(perf_counter() - start)
        _, memory = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    p95 = sorted(timings)[math.ceil(rounds * .95) - 1]
    return {'rows': size, 'rounds': rounds, 'effective': product['count'],
            'rows_per_second': round(size * rounds / sum(timings)),
            'p95_ms': round(p95 * 1000, 3), 'peak_python_bytes': memory}


def fuzz(seed, rounds):
    rng = random.Random(seed)
    rows = _worker_data(29)
    revision = {**rows[8], 'revision': 1, 'weight': 0}
    all_rows = rows + [revision, rows[-1], rows[8]]
    expected = None
    for run in range(rounds + 1):
        with connect(':memory:') as connection:
            initialize(connection)
            dispatch(connection, 'register', plan('fuzz', len(rows), ('low',)))
            if run:
                rng.shuffle(all_rows)
            cursor = 0
            while cursor < len(all_rows):
                size = rng.randint(1, 11) if run else len(all_rows)
                dispatch(connection, 'ingest', {'scan': 'fuzz', 'samples': all_rows[cursor:cursor + size]})
                cursor += size
            actual = dispatch(connection, 'preview', {'scan': 'fuzz'})['low']
            if expected is None:
                expected = actual
            elif actual != expected:
                raise DomainError(f'diverged after permutation {run} with seed {seed}', 409)
    return {'permutations': rounds, 'seed': seed, 'rows': len(all_rows),
            'exact_weight': expected['weight'], 'equal': True}
