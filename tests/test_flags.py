from radiostitch.database import DomainError
from radiostitch.observatory import missing_antenna
from support import ArchiveCase


class TestFlags(ArchiveCase):
    def test_half_open_scope_changes_only_named_bands(self):
        self.seed()
        original = self.op('preview')
        self.op('flag', **missing_antenna())
        after = self.op('preview')
        self.assertEqual(after['high'], original['high'])
        self.assertEqual([item['tick'] for item in after['low']['evidence']], [0, 2])

    def test_second_antenna_of_canonical_pair_is_excluded(self):
        self.seed()
        flag = {**missing_antenna(), 'antenna': 'c', 'start': 2, 'end': 3}
        self.op('flag', **flag)
        self.assertEqual([item['tick'] for item in self.op('preview')['low']['evidence']], [0, 1])

    def test_overlapping_masks_count_removed_row_once(self):
        self.seed()
        flag = missing_antenna()
        self.op('flag', **flag)
        self.op('flag', **{**flag, 'antenna': 'b', 'notice': 'also-b'})
        result = self.op('preview')['low']
        self.assertEqual((result['masked'], result['weight']), (1, 3))

    def test_replayed_notice_does_not_create_another_rule(self):
        flag = missing_antenna()
        self.assertTrue(self.op('flag', **flag)['stored'])
        self.assertFalse(self.op('flag', **flag)['stored'])
        self.assertEqual(len(self.op('flags')), 1)

    def test_notice_cannot_change_identity_or_evidence(self):
        flag = missing_antenna()
        self.op('flag', **flag)
        with self.assertRaisesRegex(DomainError, 'different evidence'):
            self.op('flag', **{**flag, 'antenna': 'b'})
        self.assertEqual(self.op('flags'), [flag])

    def test_scope_inspection_merges_adjacent_ranges_and_clips(self):
        flag = missing_antenna()
        self.op('flag', **{**flag, 'notice': 'initial', 'start': 0, 'end': 1})
        self.op('flag', **flag)
        scope = self.op('flag-scope', band='low', start=1, end=3)
        self.assertEqual(scope['antennas']['a']['excluded_ticks'], 1)
        self.assertEqual(scope['antennas']['a']['notices'], ['flag-frame-1'])

    def test_flag_dispatch_keeps_unreleased_band_in_staging(self):
        self.release('low')
        self.op('flag', **missing_antenna())
        self.assertFalse(self.op('summary')['released']['mid'])
        self.assertEqual(self.op('flags', band='high'), [])

    def test_notice_report_exposes_source_matches_without_adding_coverage(self):
        self.seed()
        self.op('flag', **missing_antenna())
        audit = self.op('notice-report', notice='flag-frame-1')
        self.assertEqual(audit['matches']['low'], dict(matched_cells=1, matched_effective=1, matched_weight=3))
        self.assertEqual(audit['matches']['mid']['matched_weight'], 1)
        self.assertNotIn('high', audit['matches'])
        self.assertFalse(self.op('coverage')['low']['complete'])

    def test_cell_exclusions_explain_both_notice_sources(self):
        self.seed()
        self.op('flag', **missing_antenna())
        self.op('flag', **{**missing_antenna(), 'notice': 'b-receiver', 'antenna': 'b'})
        flag = self.op('cell', band='low', tick=1, first='b', second='a')['flags']
        self.assertEqual(flag['notices_by_antenna'], {'a': ['flag-frame-1'], 'b': ['b-receiver']})
        self.assertTrue(flag['excluded'])
