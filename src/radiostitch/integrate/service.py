"""Build integrations or inspect exact prefix totals from the saved evidence."""
from itertools import islice

from ..flags.service import exclusions
from ..samples.service import live
from .reduction import BandFold


def calculate(connection, scan, band):
    scan.band_name(band)
    reducer = BandFold(band)
    reducer.feed(live(connection, scan.name, band), exclusions(connection, scan, band))
    return reducer.finish()


def preview(connection, scan, bands):
    return {band: calculate(connection, scan, band).payload() for band in bands}


def checkpoints(connection, scan, band, block_size):
    scan.band_name(band)
    mask = exclusions(connection, scan, band)
    samples = iter(live(connection, scan.name, band))
    fold = BandFold(band)
    positions = []
    read = 0
    while chunk := tuple(islice(samples, block_size)):
        fold.feed(chunk, mask)
        read += len(chunk)
        positions.append({'through': read, **fold.total.freeze().payload()})
    return {'band': band, 'checkpoints': positions,
            'product': fold.finish().payload()}


def slice_band(connection, scan, band, interval, baseline=None):
    """Drill into a clock range without losing its canonical sample coordinates."""
    scan.band_name(band)
    mask = exclusions(connection, scan, band)
    fold = BandFold(band)
    stream = live(connection, scan.name, band, window=interval, baseline=baseline)
    fold.feed(stream, mask)
    return {**interval.payload(), **fold.finish().payload()}


def trace_samples(connection, scan, band, interval, baseline):
    """Show what a single baseline actually supplied for an integration."""
    scan.band_name(band)
    mask = exclusions(connection, scan, band)
    records = []
    for sample in live(connection, scan.name, band, window=interval, baseline=baseline):
        masked = mask.matches(sample.cell)
        included = sample.effective and not masked
        weight = sample.weight if included else 0
        records.append({'sample': sample.payload(), 'antenna_excluded': masked,
                        'included': included, 'weight': weight,
                        'real_sum': weight * sample.real, 'imag_sum': weight * sample.imag})
    return {'band': band, **interval.payload(), 'baseline': list(baseline), 'records': records}


def compare_evidence(before, after):
    from .reduction import evidence_delta

    dimensions = ('real_sum', 'imag_sum', 'weight')
    differences = {dimension: after[dimension] - before[dimension] for dimension in dimensions}
    return differences, evidence_delta(before, after)
