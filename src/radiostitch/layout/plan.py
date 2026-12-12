"""Validate the declared frequency bins independently of worker arrival."""
from ..database import DomainError


def validate_bands(bands):
    if not bands:
        raise DomainError('scan has no frequency bands')
    by_frequency = sorted(bands, key=lambda band: band.lower_hz)
    names = set()
    previous_edge = 0
    for band in by_frequency:
        if band.name in names:
            raise DomainError(f'band {band.name} is repeated')
        if band.lower_hz < previous_edge:
            raise DomainError(f'band {band.name} overlaps another band')
        previous_edge = band.upper_hz
        names.add(band.name)
    return tuple(by_frequency)
