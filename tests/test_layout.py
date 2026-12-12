from radiostitch.database import DomainError
from radiostitch.layout import service
from radiostitch.observatory import plan
from support import ArchiveCase


class TestLayout(ArchiveCase):
    def test_frequency_order_is_normalized(self):
        different_order = plan()
        different_order['bands'].reverse()
        different_order['antennas'].reverse()
        self.assertEqual(self.op('register', **different_order), plan())

    def test_plan_cannot_change_in_place(self):
        with self.assertRaisesRegex(DomainError, 'different plan'):
            self.op('register', **plan(ticks=4))
        self.assertEqual(service.get(self.db, 'mosaic').clock.end, 3)

    def test_rejects_overlapping_bands(self):
        payload = plan('overlap')
        payload['bands'][1]['lower_hz'] -= 1
        with self.assertRaisesRegex(DomainError, 'overlaps'):
            self.op('register', **payload)

    def test_ambiguous_duplicate_band_is_rejected(self):
        payload = plan('duplicate')
        payload['bands'][1]['name'] = 'low'
        with self.assertRaisesRegex(DomainError, 'repeated'):
            self.op('register', **payload)

    def test_half_open_coordinate_system(self):
        layout = service.get(self.db, 'mosaic')
        self.assertEqual(layout.tick(2), 2)
        with self.assertRaisesRegex(DomainError, 'outside scan'):
            layout.tick(3)
        with self.assertRaisesRegex(DomainError, 'inside scan'):
            layout.window({'start': 0, 'end': 4})

    def test_two_real_antennas_are_required(self):
        payload = plan('bad')
        payload['antennas'] = ['a']
        with self.assertRaisesRegex(DomainError, 'at least two'):
            self.op('register', **payload)

    def test_unknown_scan_returns_not_found(self):
        with self.assertRaises(DomainError) as failure:
            self.op('preview', scan='unregistered')
        self.assertEqual(failure.exception.status, 404)

    def test_frequency_query_clips_bins_and_preserves_receiver_gaps(self):
        payload = plan('sparse')
        payload['bands'][1]['lower_hz'] += 40000
        self.op('register', **payload)
        data = self.op('receiver-bins', scan='sparse', lower_hz=1300050000, upper_hz=1300170000)
        self.assertEqual(data['gaps'], [dict(lower_hz=1300100000, upper_hz=1300140000)])
        self.assertEqual([item['band'] for item in data['bins']], ['low', 'mid'])
        self.assertTrue(all(not item['whole_band'] for item in data['bins']))
