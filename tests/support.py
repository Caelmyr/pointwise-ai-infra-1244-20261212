"""Shared test harness using the same dispatcher as the field operator."""
from contextlib import ExitStack
import hashlib
import unittest

from radiostitch.console import dispatch, initialize
from radiostitch.database import connect
from radiostitch.observatory import mosaic, plan


class ArchiveCase(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.db = stack.enter_context(connect(':memory:'))
        initialize(self.db)
        self.op('register', **plan())

    def op(self, operation, **payload):
        return dispatch(self.db, operation, {'scan': 'mosaic', **payload})

    def seed(self):
        self.op('ingest', samples=mosaic())

    def cover(self, *bands):
        return self.op('cover', spans=[dict(band=band, start=0, end=3, worker='clock') for band in bands])

    def release(self, *bands):
        self.seed()
        self.cover(*bands)
        return self.op('release', bands=list(bands))

    def hold(self, ticket, *bands):
        return self.op('claim', ticket=ticket, imager='night', bands=list(bands))

    def seal(self, ticket, artifact=None, imager='night'):
        artifact = artifact or f'{ticket}.fits'
        sha256 = hashlib.sha256(artifact.encode()).hexdigest()
        return self.op('commit-image', ticket=ticket, imager=imager, artifact=artifact, sha256=sha256)
