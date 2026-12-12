from radiostitch.database import DomainError
from support import ArchiveCase


def span(start, end, worker='blue', band='low'):
    return dict(band=band, worker=worker, start=start, end=end)


class TestCoverage(ArchiveCase):
    def test_adjacent_reports_from_different_workers_fill_clock(self):
        self.op('cover', spans=[span(1, 3, 'red'), span(0, 1)])
        low = self.op('coverage')['low']
        self.assertTrue(low['complete'])
        self.assertEqual(low['covered'], [dict(start=0, end=3)])
        self.assertEqual(low['workers'], ['blue', 'red'])

    def test_missing_terminal_tick_prevents_release(self):
        self.seed()
        self.op('cover', spans=[span(0, 2)])
        with self.assertRaisesRegex(DomainError, r'\[2,3\)'):
            self.op('release', bands=['low'])

    def test_repeated_coverage_is_idempotent(self):
        self.assertEqual(self.op('cover', spans=[span(0, 3)])['expanded'], 1)
        self.assertEqual(self.op('cover', spans=[span(1, 2)])['expanded'], 0)

    def test_late_bridge_preserves_total_span_for_one_worker(self):
        self.op('cover', spans=[span(2, 3), span(0, 1)])
        self.assertEqual(self.op('coverage')['low']['missing'], [dict(start=1, end=2)])
        self.op('cover', spans=[span(1, 2)])
        actual = self.op('worker-clock', band='low')
        self.assertEqual(actual['segments'], [dict(start=0, end=3, workers=['blue'])])

    def test_worker_clock_reports_real_overlap(self):
        self.op('cover', spans=[span(0, 2), span(1, 3, 'red')])
        actual = self.op('worker-clock', band='low')
        self.assertEqual(actual['ticks_by_worker'], dict(blue=2, red=2))
        self.assertEqual(actual['segments'][1], dict(start=1, end=2, workers=['blue', 'red']))

    def test_invalid_batch_leaves_no_partial_coverage(self):
        with self.assertRaises(DomainError):
            self.op('cover', spans=[span(0, 1), span(1, 4)])
        self.assertEqual(self.op('coverage')['low']['covered'], [])

    def test_worker_clock_clips_overlap_and_preserves_uncovered_tail(self):
        self.op('cover', spans=[span(0, 2), span(1, 2, 'red')])
        data = self.op('worker-clock', band='low', start=1, end=3)
        self.assertEqual(data['missing'], [dict(start=2, end=3)])
        self.assertEqual(data['worker_share']['blue'], dict(exclusive=0, shared=1, total=1))
        self.assertEqual(data['segments'], [dict(start=1, end=2, workers=['blue', 'red'])])
