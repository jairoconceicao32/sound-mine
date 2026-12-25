import unittest

import numpy as np

from src.models import audio_edit
from src.models.selection import Selection
from src.models.effects import engine, volume
from src.models.effects.catalog import EFFECTS

RATE = 48000
VALUES = {"duracao": 1, "echo_delay": 300, "echo_percent": 75, "reverb_delay": 1200, "reverb_percent": 80, "ganho_db": 6}


def mono_audio(seconds: int = 3) -> np.ndarray:
    rng = np.random.default_rng(5)
    return (rng.standard_normal((RATE * seconds, 1)) * 0.2).astype(np.float32)


def as_stereo(data: np.ndarray) -> np.ndarray:
    return np.broadcast_to(data, (len(data), 2)) if data.shape[1] == 1 else data


class MonoEffectTests(unittest.TestCase):
    def test_every_effect_on_mono_sounds_like_the_duplicated_stereo(self):
        mono = mono_audio()
        stereo = np.repeat(mono, 2, axis=1)
        for effect in EFFECTS:
            params = {parameter.name: VALUES[parameter.name] for parameter in effect.parameters}
            for start, end in ((0, len(mono)), (RATE // 2, RATE * 2)):
                with self.subTest(effect=effect.effect_id, start=start):
                    from_mono, mono_end = engine.apply(effect, mono, RATE, start, end, params)
                    from_stereo, stereo_end = engine.apply(effect, stereo, RATE, start, end, params)
                    self.assertEqual(mono_end, stereo_end)
                    np.testing.assert_array_equal(as_stereo(from_mono), from_stereo)

    def test_channel_wise_effects_keep_mono_and_reverb_becomes_stereo(self):
        mono = mono_audio()
        for effect in EFFECTS:
            params = {parameter.name: VALUES[parameter.name] for parameter in effect.parameters}
            with self.subTest(effect=effect.effect_id):
                candidate, _ = engine.apply(effect, mono, RATE, 0, len(mono), params)
                expected = 2 if effect.family == "reverberacao" else 1
                self.assertEqual(candidate.shape[1], expected)

    def test_volume_on_mono_matches_stereo(self):
        mono = mono_audio() * np.float32(0.25)
        stereo = np.repeat(mono, 2, axis=1)
        levels = volume.original_levels(len(mono))
        from_mono, mono_levels = volume.adjust(mono, levels, RATE, RATE, RATE * 2, volume.UP)
        from_stereo, stereo_levels = volume.adjust(stereo, levels, RATE, RATE, RATE * 2, volume.UP)
        self.assertEqual(from_mono.shape[1], 1)
        np.testing.assert_array_equal(as_stereo(from_mono), from_stereo)
        np.testing.assert_array_equal(mono_levels, stereo_levels)


class MonoEditTests(unittest.TestCase):
    def test_mono_edits_with_mono_stay_mono(self):
        mono = mono_audio()
        other = mono_audio(1)
        inserted, _ = audio_edit.insert(mono, other, RATE)
        mixed, _ = audio_edit.overlay(mono, other, RATE, 90, 40)
        removed, _ = audio_edit.remove_selection(mono, Selection(RATE, RATE * 2))
        for result in (inserted, mixed, removed):
            self.assertEqual(result.shape[1], 1)

    def test_mixing_mono_with_stereo_becomes_the_same_stereo(self):
        mono = mono_audio()
        rng = np.random.default_rng(9)
        other = (rng.standard_normal((RATE, 2)) * 0.2).astype(np.float32)
        stereo = np.repeat(mono, 2, axis=1)
        for operation in (lambda data: audio_edit.insert(data, other, RATE)[0],
                          lambda data: audio_edit.overlay(data, other, RATE, 90, 40)[0]):
            from_mono = operation(mono)
            self.assertEqual(from_mono.shape[1], 2)
            np.testing.assert_array_equal(from_mono, operation(stereo))

    def test_stereo_with_mono_other_matches_duplicated_other(self):
        rng = np.random.default_rng(13)
        stereo = (rng.standard_normal((RATE * 3, 2)) * 0.2).astype(np.float32)
        other = mono_audio(1)
        doubled = np.repeat(other, 2, axis=1)
        np.testing.assert_array_equal(audio_edit.insert(stereo, other, RATE)[0],
                                      audio_edit.insert(stereo, doubled, RATE)[0])
        np.testing.assert_array_equal(audio_edit.overlay(stereo, other, RATE, 90, 40)[0],
                                      audio_edit.overlay(stereo, doubled, RATE, 90, 40)[0])


if __name__ == "__main__":
    unittest.main()
