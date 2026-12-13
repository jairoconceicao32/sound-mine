import unittest

import numpy as np

from src.models import audio_buffer
from src.models.audio_buffer import Allocation
from src.models.audio_track import AudioTrack, TrackError, concat, distinct_bytes
from src.models.effects import engine, volume
from src.models.effects.contract import EffectDefinitionError, EffectSpec
from src.models.effects.echo import ECHO
from src.models.effects.errors import EffectError
from src.models.effects.fade import FADE_IN, FADE_OUT

RATE = 1000
BLOCK = 1000


def noise(frames: int, channels: int = 2, amplitude: float = 0.3) -> np.ndarray:
    generator = np.random.default_rng(frames + channels)
    return generator.uniform(-amplitude, amplitude, (frames, channels)).astype(np.float32)


def defaults(effect: EffectSpec) -> dict[str, int]:
    return {parameter.name: parameter.default for parameter in effect.parameters}


def custom(process, region=None, adds_tail=False) -> EffectSpec:
    return EffectSpec(effect_id="teste", label="Teste", key="T", family=None, uses_selection=True,
                      parameters=(), help_text="Efeito de teste.", process=process,
                      adds_tail=adds_tail, region=region)


def new_owners(candidate: AudioTrack, data: AudioTrack) -> set[int]:
    return candidate.owners() - data.owners()


class LevelTrackTests(unittest.TestCase):
    def test_levels_are_one_dimensional_tracks(self):
        levels = AudioTrack.from_array(np.arange(10, dtype=np.float32), 4)
        self.assertEqual(levels.shape, (10,))
        self.assertEqual(levels.ndim, 1)
        self.assertIsNone(levels.channels)
        np.testing.assert_array_equal(concat(levels.slice(0, 3), levels.slice(5, 10)),
                                      np.r_[0:3, 5:10].astype(np.float32))

    def test_levels_and_audio_cannot_be_joined(self):
        with self.assertRaises(TrackError):
            concat(volume.original_levels(3), AudioTrack.from_array(noise(3)))

    def test_scratch_reads_are_not_counted_by_the_allocation(self):
        track = AudioTrack.from_array(noise(100), 10)
        allocation = Allocation(0, 10 ** 9, False)
        with audio_buffer.allocating(allocation):
            np.testing.assert_array_equal(track.scratch(5, 50), track.read(5, 50))
        self.assertEqual(allocation.used, 45 * 2 * 4)

    def test_original_levels_cost_no_memory(self):
        levels = volume.original_levels(10 ** 7)
        self.assertTrue(volume.is_original(levels))
        self.assertEqual(volume.level_bytes(levels), 0)
        self.assertEqual(volume.level_bytes(volume.extend_levels(levels, 2 * 10 ** 7)), 0)


class RegionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = noise(10 * RATE)
        self.data = AudioTrack.from_array(self.raw, BLOCK)

    def test_fade_creates_blocks_only_for_its_duration(self):
        values = {**defaults(FADE_OUT), "duracao": 2}
        candidate, end = engine.apply(FADE_OUT, self.data, RATE, 0, len(self.data), values)
        self.assertEqual(end, len(self.data))
        self.assertEqual(distinct_bytes(*(block for block in candidate.blocks
                                          if id(block.base) not in self.data.owners())), 2 * RATE * 2 * 4)
        np.testing.assert_array_equal(candidate.read(0, 8 * RATE), self.raw[:8 * RATE])
        expected = self.raw[8 * RATE:] * np.linspace(1.0, 0.0, 2 * RATE, dtype=np.float32)[:, np.newaxis]
        np.testing.assert_array_equal(candidate.read(8 * RATE, 10 * RATE), expected)

    def test_fade_in_on_selection_keeps_the_rest_shared(self):
        values = {**defaults(FADE_IN), "duracao": 1}
        candidate, _ = engine.apply(FADE_IN, self.data, RATE, 3 * RATE, 7 * RATE, values)
        self.assertEqual(candidate.slice(4 * RATE, 10 * RATE).owners(), self.data.slice(4 * RATE, 10 * RATE).owners())
        self.assertEqual(candidate.slice(0, 3 * RATE).owners(), self.data.slice(0, 3 * RATE).owners())

    def test_fade_longer_than_selection_is_refused(self):
        values = {**defaults(FADE_IN), "duracao": 5}
        with self.assertRaises(EffectError) as raised:
            engine.apply(FADE_IN, self.data, RATE, 0, 4 * RATE, values)
        self.assertIn("duração", raised.exception.reason)

    def test_tail_mixes_only_the_following_audio(self):
        start, end = 2 * RATE, 4 * RATE
        candidate, effect_end = engine.apply(ECHO, self.data, RATE, start, end, defaults(ECHO))
        self.assertGreater(effect_end, end)
        self.assertEqual(len(candidate), len(self.data))
        self.assertEqual(candidate.slice(effect_end, len(self.data)).owners(),
                         self.data.slice(effect_end, len(self.data)).owners())
        self.assertEqual(candidate.slice(0, start).owners(), self.data.slice(0, start).owners())

    def test_tail_past_the_end_extends_the_audio(self):
        candidate, effect_end = engine.apply(ECHO, self.data, RATE, 8 * RATE, len(self.data), defaults(ECHO))
        self.assertEqual(len(candidate), effect_end)
        self.assertGreater(effect_end, len(self.data))

    def test_loud_result_lowers_only_the_effect_region(self):
        def louder(data, rate, parameters):
            return data * np.float32(4)

        candidate, _ = engine.apply(custom(louder), self.data, RATE, 0, RATE, {})
        gain = np.float32(engine.PEAK_LIMIT / float(np.abs(self.raw[:RATE] * np.float32(4)).max()))
        np.testing.assert_array_equal(candidate.read(0, RATE), self.raw[:RATE] * np.float32(4) * gain)
        self.assertEqual(candidate.slice(RATE, len(self.data)).owners(),
                         self.data.slice(RATE, len(self.data)).owners())
        self.assertLessEqual(engine.peak(candidate), engine.PEAK_LIMIT + engine.PEAK_TOLERANCE)

    def test_tail_region_is_normalized_together_with_the_selection(self):
        loud = AudioTrack.from_array(noise(10 * RATE, amplitude=0.9), BLOCK)
        start, end = 2 * RATE, 4 * RATE
        candidate, effect_end = engine.apply(ECHO, loud, RATE, start, end, defaults(ECHO))
        self.assertLessEqual(engine.peak(candidate.slice(start, effect_end)),
                             engine.PEAK_LIMIT + engine.PEAK_TOLERANCE)
        np.testing.assert_array_equal(candidate.read(0, start), loud.read(0, start))
        np.testing.assert_array_equal(candidate.read(effect_end, len(loud)), loud.read(effect_end, len(loud)))

    def test_mono_audio_with_stereo_result_becomes_stereo(self):
        mono = AudioTrack.from_array(noise(3 * RATE, 1), BLOCK)

        def stereo(data, rate, parameters):
            return np.repeat(data, 2, axis=1) * np.float32(0.5)

        candidate, _ = engine.apply(custom(stereo), mono, RATE, RATE, 2 * RATE, {})
        self.assertEqual(candidate.channels, 2)
        np.testing.assert_array_equal(candidate.read(0, RATE), np.repeat(mono.read(0, RATE), 2, axis=1))

    def test_invalid_region_is_an_internal_error(self):
        for region in ((0, 0), (5, 2), (0, 10 ** 9), [0, 1], (0.0, 1.0)):
            effect = custom(lambda data, rate, parameters: data.copy(), lambda length, rate, parameters: region)
            with self.subTest(region=region), self.assertRaises(EffectError), self.assertLogs(engine.logger):
                engine.apply(effect, self.data, RATE, 0, RATE, {})

    def test_region_and_tail_cannot_be_combined(self):
        with self.assertRaises(EffectDefinitionError):
            custom(lambda data, rate, parameters: data, lambda length, rate, parameters: (0, 1), adds_tail=True)


class VolumeBlockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = noise(10 * RATE, amplitude=0.2)
        self.data = AudioTrack.from_array(self.raw, BLOCK)

    def test_whole_audio_levels_cost_no_memory(self):
        candidate, levels = volume.adjust(self.data, volume.original_levels(len(self.data)), RATE,
                                          0, len(self.data), volume.UP)
        self.assertEqual(volume.level_bytes(levels), 0)
        np.testing.assert_array_equal(np.asarray(levels), 125)
        np.testing.assert_allclose(np.asarray(candidate), self.raw * 1.25, rtol=1e-6)

    def test_selection_shares_audio_and_levels_outside(self):
        levels = volume.original_levels(len(self.data))
        candidate, updated = volume.adjust(self.data, levels, RATE, 3 * RATE, 5 * RATE, volume.DOWN)
        self.assertEqual(candidate.slice(5 * RATE, 10 * RATE).owners(),
                         self.data.slice(5 * RATE, 10 * RATE).owners())
        self.assertTrue(volume.is_original(updated.slice(5 * RATE, 10 * RATE)))
        self.assertLessEqual(volume.level_bytes(updated), 2 * (round(RATE * volume.TRANSITION_SECONDS) + 2) * 4)


if __name__ == "__main__":
    unittest.main()
