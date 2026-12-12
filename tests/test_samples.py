from radiostitch.database import DomainError
from radiostitch.observatory import sample
from support import ArchiveCase


class TestSamples(ArchiveCase):
    def test_reverse_orientation_is_exact_replay(self):
        left = sample('low', 0, 'a', 'b', 8, 6, 1)
        reverse = sample('low', 0, 'b', 'a', 8, -6, 1)
        counts = self.op('ingest', samples=[reverse, left])
        self.assertEqual(counts, dict(stored=1, received=2, replayed=1))
        self.assertEqual(self.op('evidence', band='low', tick=0, first='b', second='a'), [left])

    def test_late_old_revision_cannot_replace_mask_tombstone(self):
        old = sample('low', 1, 'a', 'b', 125, 31, 3)
        new = {**old, 'valid': False, 'revision': 4}
        self.op('ingest', samples=[new])
        self.op('ingest', samples=[old])
        self.assertFalse(self.op('preview')['low']['available'])
        report = self.op('acquisition', band='low')
        self.assertEqual(report['superseded_revisions'], 1)
        self.assertEqual(report['baselines'][0]['invalid'], 1)

    def test_conflicting_retry_rolls_back_preceding_cell(self):
        first = sample('low', 0, 'a', 'b', 8, 5, 1)
        self.op('ingest', samples=[first])
        with self.assertRaisesRegex(DomainError, 'conflicting revision'):
            self.op('ingest', samples=[{**first, 'tick': 1}, {**first, 'real': 0}])
        self.assertEqual(self.op('preview')['low']['count'], 1)

    def test_equal_revision_conflict_within_a_batch(self):
        first = sample('low', 0, 'a', 'b', 8, 5, 1)
        with self.assertRaisesRegex(DomainError, 'conflicting revision'):
            self.op('ingest', samples=[first, {**first, 'imag': 0}])
        self.assertEqual(self.op('preview')['low']['evidence'], [])

    def test_published_band_accepts_only_known_replays(self):
        self.release('low')
        first = sample('low', 0, 'a', 'c', 10, -2, 2)
        self.assertEqual(self.op('ingest', samples=[first])['replayed'], 1)
        with self.assertRaisesRegex(DomainError, 'already been released'):
            self.op('ingest', samples=[{**first, 'revision': 1}])

    def test_zero_weight_is_retained_for_diagnostics_only(self):
        self.op('ingest', samples=[sample('low', 1, 'a', 'b', 10**18, 0, 0)])
        stat = self.op('acquisition', band='low')['baselines'][0]
        self.assertEqual((stat['zero_weight'], stat['active_weight']), (1, 0))

    def test_band_and_scan_isolate_equal_baseline_ticks(self):
        self.op('register', scan='neighbor', start=0, end=3, antennas=['a', 'b'],
                bands=[dict(name='low', lower_hz=10, upper_hz=20)])
        one = sample('low', 0, 'a', 'b', 1, 0, 1)
        self.op('ingest', samples=[one, {**one, 'band': 'high', 'real': 17}])
        self.op('ingest', scan='neighbor', samples=[{**one, 'real': 42}])
        result = self.op('preview')
        self.assertEqual((result['low']['real_sum'], result['high']['real_sum']), (1, 17))
        self.assertEqual(self.op('preview', scan='neighbor')['low']['real_sum'], 42)

    def test_later_tombstone_is_exposed_with_its_valid_predecessor(self):
        one = sample('low', 1, 'a', 'b', 11, 3, 2)
        newest = {**one, 'revision': 1, 'valid': False}
        self.op('ingest', samples=[newest, one])
        result = self.op('cell', band='low', tick=1, first='b', second='a')
        self.assertEqual(result['latest'], newest)
        self.assertFalse(result['eligible'])
        self.assertEqual(result['valid_predecessors'], [0])
        self.assertFalse(result['flags']['excluded'])
