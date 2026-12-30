import unittest
from unittest import mock

import numpy as np

from src.models.audio_buffer import Allocation, allocating
from src.models.audio_track import AudioTrack
from src.models.effects import engine, inverter, progress
from src.models.effects.catalog import EFFECTS, find_effect
from src.models.effects.errors import EffectError

RATE = 100


def ramp(count: int, channels: int = 2) -> np.ndarray:
    values = np.linspace(-0.5, 0.5, count, dtype=np.float32)
    columns = [values * (index + 1) / channels for index in range(channels)]
    return np.ascontiguousarray(np.column_stack(columns), dtype=np.float32)


def run(data, start=0, end=None, values=None):
    end = len(data) if end is None else end
    return np.asarray(engine.run(inverter.INVERTER, data, RATE, start, end, values or {}).read(0, len(data)))


class WholeAudioTests(unittest.TestCase):
    def test_audio_is_played_backwards(self):
        data = ramp(500)
        np.testing.assert_array_equal(run(data), data[::-1])

    def test_channels_are_kept_in_place(self):
        data = ramp(300)
        result = run(data)
        np.testing.assert_array_equal(result[:, 0], data[::-1, 0])
        np.testing.assert_array_equal(result[:, 1], data[::-1, 1])

    def test_length_and_channels_are_preserved(self):
        for channels in (1, 2):
            with self.subTest(channels=channels):
                result = run(ramp(400, channels))
                self.assertEqual(result.shape, (400, channels))

    def test_inverting_twice_restores_the_original(self):
        data = ramp(400)
        np.testing.assert_array_equal(run(run(data)), data)

    def test_input_is_not_changed(self):
        data = ramp(400)
        original = data.copy()
        run(data)
        np.testing.assert_array_equal(data, original)


class SelectionTests(unittest.TestCase):
    def test_only_selection_is_inverted(self):
        data = ramp(1000)
        result = run(data, 200, 700)
        np.testing.assert_array_equal(result[:200], data[:200])
        np.testing.assert_array_equal(result[200:700], data[200:700][::-1])
        np.testing.assert_array_equal(result[700:], data[700:])

    def test_selection_at_audio_edges(self):
        data = ramp(1000)
        for start, end in ((0, 300), (600, 1000)):
            with self.subTest(start=start, end=end):
                result = run(data, start, end)
                np.testing.assert_array_equal(result[start:end], data[start:end][::-1])
                self.assertEqual(result.shape, data.shape)

    def test_single_frame_selection_keeps_audio(self):
        data = ramp(100)
        np.testing.assert_array_equal(run(data, 50, 51), data)


class ProcessTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(inverter, "BLOCK_FRAMES", 60)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_result_is_made_of_independent_blocks(self):
        data = ramp(200)
        result = inverter.inverter(data, RATE, {})
        self.assertEqual([len(block) for block in result.blocks], [60, 60, 60, 20])
        for block in result.blocks:
            self.assertFalse(np.may_share_memory(block, data))
        np.testing.assert_array_equal(np.asarray(result), data[::-1])

    def test_blocks_of_other_sizes_are_inverted(self):
        data = ramp(500, 1)
        track = AudioTrack.from_array(data, 70)
        result = engine.run(inverter.INVERTER, track, RATE, 30, 410, {})
        np.testing.assert_array_equal(np.asarray(result)[30:410], data[30:410][::-1])

    def test_only_the_result_counts_as_memory(self):
        allocation = Allocation(0, 1 << 30, False)
        with allocating(allocation):
            engine.run(inverter.INVERTER, AudioTrack.from_array(ramp(500), 70), RATE, 0, 500, {})
        self.assertEqual(allocation.used, 500 * 2 * 4)

    def test_cancel_stops_at_next_block(self):
        reports = []

        def cancel(fraction):
            reports.append(fraction)
            raise progress.Canceled()

        with progress.reporting(cancel), self.assertRaises(progress.Canceled):
            inverter.inverter(ramp(200), RATE, {})
        self.assertEqual(reports, [0.3])


class InvalidInputTests(unittest.TestCase):
    def test_unknown_parameter_is_refused(self):
        with self.assertLogs(engine.logger, level="WARNING"), self.assertRaises(EffectError):
            run(ramp(100), values={"duracao": 1})

    def test_empty_selection_is_refused(self):
        with self.assertRaises(EffectError):
            run(ramp(100), 50, 50)


class CatalogTests(unittest.TestCase):
    def test_inverter_is_in_the_catalog_with_its_key(self):
        self.assertIs(find_effect("inverter"), inverter.INVERTER)
        self.assertIn(inverter.INVERTER, EFFECTS)
        self.assertEqual(inverter.INVERTER.key, "T")

    def test_inverter_uses_selection_has_no_family_and_no_parameters(self):
        effect = inverter.INVERTER
        self.assertTrue(effect.uses_selection)
        self.assertIsNone(effect.family)
        self.assertEqual(effect.parameters, ())
        self.assertFalse(effect.adds_tail)


if __name__ == "__main__":
    unittest.main()
