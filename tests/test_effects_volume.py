import unittest
from unittest import mock

import numpy as np

from src.models.audio_buffer import Allocation, allocating
from src.models.audio_track import AudioTrack, distinct_bytes
from src.models.effects import engine, progress, volume
from src.models.effects.catalog import EFFECTS
from src.models.effects.errors import EffectError
from src.models.effects.volume import DOWN, UP

RATE = 1000
TRANSITION = round(RATE * volume.TRANSITION_SECONDS)


def frames(count: int, peak: float = 0.4) -> np.ndarray:
    values = np.full(count, peak, dtype=np.float32)
    values[1::2] = -peak
    return np.column_stack((values, values))


def apply(data, levels, direction, start=0, end=None):
    return volume.adjust(data, levels, RATE, start, len(data) if end is None else end, direction)


class WholeAudioTests(unittest.TestCase):
    def setUp(self):
        self.data = frames(200)
        self.levels = volume.original_levels(200)

    def test_increase_goes_to_next_level_without_transitions(self):
        candidate, levels = apply(self.data, self.levels, UP)
        np.testing.assert_allclose(candidate, self.data * 1.25, rtol=1e-6)
        self.assertTrue(np.all(np.asarray(levels) == 125))

    def test_scale_goes_up_to_200_and_then_refuses(self):
        data, levels = self.data, self.levels
        for expected in (125, 150, 175, 200):
            data, levels = apply(frames(200, 0.1), levels, UP)
            self.assertTrue(np.all(np.asarray(levels) == expected))
        with self.assertRaises(EffectError) as raised:
            apply(frames(200, 0.1), levels, UP)
        self.assertEqual(raised.exception.reason, volume.MAX_MESSAGE)

    def test_scale_goes_down_to_25_and_then_refuses(self):
        data, levels = self.data, self.levels
        for expected in (75, 50, 25):
            data, levels = apply(data, levels, DOWN)
            self.assertTrue(np.all(np.asarray(levels) == expected))
        with self.assertRaises(EffectError) as raised:
            apply(data, levels, DOWN)
        self.assertEqual(raised.exception.reason, volume.MIN_MESSAGE)

    def test_single_scale_crosses_100_in_both_directions(self):
        data, levels = apply(self.data, self.levels, UP)
        data, levels = apply(data, levels, UP)
        data, levels = apply(data, levels, DOWN)
        self.assertTrue(np.all(np.asarray(levels) == 125))
        data, levels = apply(data, levels, DOWN)
        data, levels = apply(data, levels, DOWN)
        self.assertTrue(np.all(np.asarray(levels) == 75))
        data, levels = apply(data, levels, UP)
        self.assertTrue(np.all(np.asarray(levels) == 100))

    def test_original_volume_is_the_fixed_reference(self):
        data, levels = apply(self.data, self.levels, UP)
        data, levels = apply(data, levels, UP)
        data, levels = apply(data, levels, DOWN)
        np.testing.assert_allclose(data, self.data * 1.25, rtol=1e-5)

    def test_inputs_are_not_changed(self):
        data, levels = self.data.copy(), np.array(self.levels)
        apply(self.data, self.levels, UP)
        np.testing.assert_array_equal(self.data, data)
        np.testing.assert_array_equal(self.levels, levels)


class ClippingTests(unittest.TestCase):
    def test_increase_that_would_clip_is_refused_with_its_own_message(self):
        data = frames(100, 0.9)
        with self.assertRaises(EffectError) as raised:
            apply(data, volume.original_levels(100), UP)
        self.assertEqual(raised.exception.reason, volume.DISTORTION_MESSAGE)
        self.assertNotEqual(volume.DISTORTION_MESSAGE, volume.MAX_MESSAGE)

    def test_scale_limit_is_checked_before_clipping(self):
        levels = np.full(100, 200, dtype=np.float32)
        with self.assertRaises(EffectError) as raised:
            apply(frames(100, 0.9), levels, UP)
        self.assertEqual(raised.exception.reason, volume.MAX_MESSAGE)

    def test_limit_is_098(self):
        self.assertEqual(volume.CLIP_LIMIT, 0.98)

    def test_increase_up_to_the_limit_is_accepted(self):
        candidate, _ = apply(frames(100, 0.78), volume.original_levels(100), UP)
        self.assertLessEqual(float(np.abs(candidate).max()), volume.CLIP_LIMIT)

    def test_increase_just_above_the_limit_is_refused(self):
        with self.assertRaises(EffectError) as raised:
            apply(frames(100, 0.79), volume.original_levels(100), UP)
        self.assertEqual(raised.exception.reason, volume.DISTORTION_MESSAGE)

    def test_decrease_is_never_refused_for_clipping(self):
        candidate, levels = apply(frames(100, 1.0), volume.original_levels(100), DOWN)
        self.assertTrue(np.all(np.asarray(levels) == 75))


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.data = frames(400, 0.2)
        self.levels = volume.original_levels(400)

    def test_audio_outside_selection_is_preserved(self):
        candidate, levels = apply(self.data, self.levels, UP, 100, 300)
        np.testing.assert_array_equal(candidate[:100], self.data[:100])
        np.testing.assert_array_equal(candidate[300:], self.data[300:])
        self.assertTrue(np.all(levels[:100] == 100))
        self.assertTrue(np.all(levels[300:] == 100))

    def test_selection_has_its_own_level(self):
        data, levels = apply(self.data, self.levels, UP)
        data, levels = apply(data, levels, UP)
        data, levels = apply(data, levels, UP, 100, 300)
        self.assertTrue(np.all(levels[100 + TRANSITION:300 - TRANSITION] == 175))
        self.assertTrue(np.all(levels[:100] == 150))
        np.testing.assert_allclose(data[150:250], self.data[150:250] * 1.75, rtol=1e-5)

    def test_transitions_inside_selection_borders(self):
        _, levels = apply(self.data, self.levels, UP, 100, 300)
        borders = levels[100:100 + TRANSITION]
        self.assertTrue(np.all(np.diff(borders) > 0))
        self.assertTrue(np.all((borders > 100) & (borders < 125)))
        self.assertTrue(np.all(np.diff(levels[300 - TRANSITION:300]) < 0))
        self.assertLess(float(np.abs(np.diff(levels)).max()), 25 / TRANSITION + 1e-3)

    def test_audio_edges_have_no_transition(self):
        _, levels = apply(self.data, self.levels, UP, 0, 200)
        self.assertEqual(levels[0], 125)
        self.assertTrue(np.all(np.diff(levels[200 - TRANSITION:200]) < 0))
        _, levels = apply(self.data, self.levels, UP, 200, 400)
        self.assertEqual(levels[-1], 125)

    def test_short_selection_shortens_transition(self):
        self.assertEqual(volume.transition_frames(RATE, 6), 3)
        self.assertEqual(volume.transition_frames(RATE, 1), 0)
        _, levels = apply(self.data, self.levels, UP, 100, 101)
        self.assertEqual(levels[100], 125)

    def test_increase_levels_by_highest_part(self):
        levels = np.array(self.levels)
        levels[200:] = 150
        _, updated = apply(self.data, levels, UP, 150, 250)
        self.assertTrue(np.all(updated[150 + TRANSITION:250 - TRANSITION] == 175))

    def test_decrease_levels_by_lowest_part(self):
        levels = np.array(self.levels)
        levels[200:] = 150
        _, updated = apply(self.data, levels, DOWN, 150, 250)
        self.assertTrue(np.all(updated[150 + TRANSITION:250 - TRANSITION] == 75))

    def test_part_at_maximum_refuses_increase(self):
        levels = np.array(self.levels)
        levels[200:] = 200
        with self.assertRaises(EffectError) as raised:
            apply(self.data, levels, UP, 150, 250)
        self.assertEqual(raised.exception.reason, volume.MAX_MESSAGE)

    def test_part_at_minimum_refuses_decrease(self):
        levels = np.array(self.levels)
        levels[200:] = 25
        with self.assertRaises(EffectError) as raised:
            apply(self.data, levels, DOWN, 150, 250)
        self.assertEqual(raised.exception.reason, volume.MIN_MESSAGE)

    def test_change_stays_continuous_over_previous_transition(self):
        data, levels = apply(self.data, self.levels, UP, 200, 400)
        data, levels = apply(data, levels, UP, 100, 300)
        ratio = np.asarray(levels) / 100
        np.testing.assert_allclose(data, self.data * ratio[:, np.newaxis], rtol=1e-5)
        self.assertLess(float(np.abs(np.diff(levels)).max()), 50 / TRANSITION + 1e-3)


class InvalidInputTests(unittest.TestCase):
    def test_invalid_inputs_are_refused(self):
        data = frames(10)
        levels = volume.original_levels(10)
        cases = [
            (data.astype(np.float64), levels, RATE, 0, 10, UP),
            (data, np.asarray(levels).astype(np.float64), RATE, 0, 10, UP),
            (data, volume.original_levels(9), RATE, 0, 10, UP),
            (data, np.zeros(10, dtype=np.float32), RATE, 0, 10, UP),
            (data, np.full(10, np.nan, dtype=np.float32), RATE, 0, 10, UP),
            (data, levels, 0, 0, 10, UP),
            (data, levels, RATE, 5, 5, UP),
            (data, levels, RATE, 0, 11, UP),
            (data, levels, RATE, 0, 10, "lado"),
        ]
        for case in cases:
            with self.subTest(case=case[2:]), self.assertRaises(EffectError):
                volume.adjust(*case)


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.data = frames(200)
        self.levels = volume.original_levels(200)
        patcher = mock.patch.object(volume, "SCAN_FRAMES", 50)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_block_reports_growing_progress(self):
        reports = []
        with progress.reporting(reports.append):
            apply(self.data, self.levels, DOWN)
        self.assertEqual(reports, [0.25, 0.5, 0.75, 1.0])

    def test_increase_reports_the_same_progress(self):
        reports = []
        with progress.reporting(reports.append):
            apply(self.data, self.levels, UP)
        self.assertEqual(reports, [0.25, 0.5, 0.75, 1.0])

    def test_distortion_is_refused_before_using_memory(self):
        self.data[-1] = 0.9
        allocation = Allocation(0, 1 << 30, False)
        with allocating(allocation), self.assertRaises(EffectError) as raised:
            apply(self.data, self.levels, UP)
        self.assertEqual(raised.exception.reason, volume.DISTORTION_MESSAGE)
        self.assertEqual(allocation.used, 0)

    def test_negative_peak_is_refused(self):
        self.data[120] = -0.9
        with self.assertRaises(EffectError) as raised:
            apply(self.data, self.levels, UP)
        self.assertEqual(raised.exception.reason, volume.DISTORTION_MESSAGE)

    def test_peak_inside_transition_uses_the_reduced_gain(self):
        self.data[100] = 0.9
        candidate, _ = apply(self.data, self.levels, UP, 100, 200)
        self.assertLessEqual(float(np.abs(np.asarray(candidate)).max()), volume.CLIP_LIMIT)

    def test_invalid_samples_are_not_reported_as_distortion(self):
        for value in (np.nan, np.inf, -np.inf):
            with self.subTest(value=value), self.assertRaises(EffectError) as raised:
                self.data[60] = value
                apply(self.data, self.levels, UP)
            self.assertNotEqual(raised.exception.reason, volume.DISTORTION_MESSAGE)

    def test_progress_of_selection_goes_from_its_start_to_its_end(self):
        reports = []
        with progress.reporting(reports.append):
            apply(self.data, self.levels, DOWN, 100, 200)
        self.assertEqual(reports, [0.5, 1.0])

    def test_cancel_stops_at_next_block_and_keeps_audio(self):
        original = self.data.copy()
        reports = []

        def cancel(fraction):
            reports.append(fraction)
            raise progress.Canceled()

        with progress.reporting(cancel), self.assertRaises(progress.Canceled):
            apply(self.data, self.levels, DOWN)
        self.assertEqual(reports, [0.25])
        np.testing.assert_array_equal(self.data, original)


class SharedAudioTests(unittest.TestCase):
    def setUp(self):
        self.data = AudioTrack.from_array(frames(4000, 0.3), 700)
        self.levels = volume.original_levels(4000)

    def test_whole_audio_uses_no_new_memory(self):
        for direction in (UP, DOWN):
            with self.subTest(direction=direction):
                candidate, _ = apply(self.data, self.levels, direction)
                self.assertEqual(distinct_bytes(self.data, candidate), distinct_bytes(self.data))

    def test_selection_only_stores_its_transitions(self):
        candidate, _ = apply(self.data, self.levels, UP, 1000, 3000)
        self.assertEqual(distinct_bytes(self.data, candidate) - distinct_bytes(self.data), 2 * TRANSITION * 2 * 4)

    def test_raising_and_lowering_gives_back_the_exact_audio(self):
        data, levels = apply(self.data, self.levels, UP)
        data, levels = apply(data, levels, DOWN)
        np.testing.assert_array_equal(np.asarray(data), np.asarray(self.data))

    def test_next_effect_uses_the_changed_volume_and_keeps_both_audios(self):
        original = np.asarray(self.data)
        changed, _ = apply(self.data, self.levels, UP, 1000, 3000)
        heard = np.asarray(changed)
        for effect in EFFECTS:
            values = {parameter.name: parameter.default or 6 for parameter in effect.parameters}
            if "duracao" in values and effect.effect_id.startswith("fade"):
                values["duracao"] = 1
            with self.subTest(effect=effect.effect_id):
                result = engine.run(effect, changed, RATE, 500, 3500, values)
                expected = engine.run(effect, AudioTrack.from_array(heard, 700), RATE, 500, 3500, values)
                np.testing.assert_array_equal(np.asarray(result), np.asarray(expected))
                np.testing.assert_array_equal(np.asarray(changed), heard)
                np.testing.assert_array_equal(np.asarray(self.data), original)


if __name__ == "__main__":
    unittest.main()
