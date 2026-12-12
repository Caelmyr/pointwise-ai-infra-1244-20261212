"""Detect conflicting descriptions of a correlation before selecting its revision."""
from ..database import DomainError


def require_same(observed, incoming):
    if observed != incoming:
        cell = incoming.cell
        raise DomainError(f'conflicting revision {incoming.revision} of '
                          f'{cell.band}:{cell.tick}:{cell.first}-{cell.second}', 409)


def distinct_revisions(samples):
    revisions = {}
    for sample in samples:
        key = (sample.cell, sample.revision)
        if key in revisions:
            require_same(revisions[key], sample)
        revisions[key] = sample
    return revisions.values()
