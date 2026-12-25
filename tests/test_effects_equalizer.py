import unittest
from unittest import mock

import numpy as np

from src.controllers.effect_form import build_effect_form
from src.models.effects import engine, equalizer
from src.models.effects.catalog import EFFECTS, find_effect
from src.models.effects.contract import SOURCE_ASKED, EffectDefinitionError, EffectParameter
from src.models.effects.errors import EffectError

RATE = 48000


def sine(frequency: float, seconds: float = 1.0, channels: int = 2, amplitude: float = 0.05) -> np.ndarray:
    time = np.arange(int(RATE * seconds)) / RATE
    wave = (amplitude * np.sin(2 * np.pi * frequency * time)).astype(np.float32)
    return np.repeat(wave[:, np.newaxis], channels, axis=1)


def run(effect, data, gain, start=0, end=None):
    result = engine.run(effect, data, RATE, start, len(data) if end is None else end, {equalizer.GAIN: gain})
    return np.asarray(result)


def level_db(data: np.ndarray) -> float:
    middle = data[len(data) // 4:-len(data) // 4].astype(np.float64)
    return 20 * np.log10(np.sqrt(np.mean(middle ** 2)))


def change_db(effect, frequency, gain, channels=2):
    data = sine(frequency, channels=channels)
    return level_db(run(effect, data, gain)) - level_db(data)


class BassTests(unittest.TestCase):
    def test_boosts_and_cuts_low_sounds(self):
        self.assertAlmostEqual(change_db(equalizer.BASS, 30, 12), 12, delta=1.0)
        self.assertAlmostEqual(change_db(equalizer.BASS, 30, -12), -12, delta=1.0)

    def test_keeps_high_sounds(self):
        self.assertAlmostEqual(change_db(equalizer.BASS, 8000, 20), 0, delta=0.1)
        self.assertAlmostEqual(change_db(equalizer.BASS, 8000, -20), 0, delta=0.1)


class TrebleTests(unittest.TestCase):
    def test_boosts_and_cuts_high_sounds(self):
        self.assertAlmostEqual(change_db(equalizer.TREBLE, 12000, 12), 12, delta=1.0)
        self.assertAlmostEqual(change_db(equalizer.TREBLE, 12000, -12), -12, delta=1.0)

    def test_keeps_low_sounds(self):
        self.assertAlmostEqual(change_db(equalizer.TREBLE, 50, 20), 0, delta=0.1)
        self.assertAlmostEqual(change_db(equalizer.TREBLE, 50, -20), 0, delta=0.1)


class EqualizerBehaviourTests(unittest.TestCase):
    def test_works_in_mono(self):
        self.assertAlmostEqual(change_db(equalizer.BASS, 30, 12, channels=1), 12, delta=1.0)

    def test_keeps_length_channels_and_finite_values(self):
        for effect in (equalizer.BASS, equalizer.TREBLE):
            for channels in (1, 2):
                with self.subTest(efeito=effect.effect_id, canais=channels):
                    data = sine(440, seconds=0.7, channels=channels)
                    result = run(effect, data, 6)
                    self.assertEqual(result.shape, data.shape)
                    self.assertEqual(result.dtype, np.float32)
                    self.assertTrue(np.isfinite(result).all())

    def test_zero_db_is_refused(self):
        with self.assertRaises(EffectError) as raised:
            run(equalizer.BASS, sine(100), 0)
        self.assertEqual(raised.exception.reason, equalizer.NO_CHANGE[0])

    def test_values_outside_limits_are_refused(self):
        for gain in (equalizer.GAIN_MIN - 1, equalizer.GAIN_MAX + 1):
            with self.subTest(ganho=gain), self.assertRaises(EffectError):
                run(equalizer.TREBLE, sine(100), gain)

    def test_small_blocks_give_the_same_result(self):
        rng = np.random.default_rng(3)
        data = (rng.standard_normal((RATE * 2, 2)) * 0.05).astype(np.float32)
        whole = run(equalizer.BASS, data, 9)
        with mock.patch.object(equalizer, "BLOCK_FRAMES", 4096):
            blocks = run(equalizer.BASS, data, 9)
        np.testing.assert_allclose(blocks, whole, atol=1e-6)

    def test_selection_keeps_audio_outside_and_joins_smoothly(self):
        data = sine(60, seconds=3)
        start, end = RATE, 2 * RATE
        result = run(equalizer.BASS, data, 12, start, end)
        np.testing.assert_array_equal(result[:start], data[:start])
        np.testing.assert_array_equal(result[end:], data[end:])
        self.assertAlmostEqual(float(result[start, 0]), float(data[start, 0]), places=6)
        self.assertAlmostEqual(float(result[end - 1, 0]), float(data[end - 1, 0]), places=6)
        self.assertGreater(level_db(result[start:end]), level_db(data[start:end]) + 9)

    def test_strong_boost_is_normalized_without_clipping(self):
        data = sine(40, seconds=2, amplitude=0.5)
        result = run(equalizer.BASS, data, 20)
        self.assertLessEqual(float(np.abs(result).max()), engine.PEAK_LIMIT + engine.PEAK_TOLERANCE)


class EqualizerDefinitionTests(unittest.TestCase):
    def test_bass_and_treble_are_in_the_catalog_with_their_letters(self):
        self.assertIs(find_effect("graves"), equalizer.BASS)
        self.assertIs(find_effect("agudos"), equalizer.TREBLE)
        self.assertEqual((equalizer.BASS.key, equalizer.TREBLE.key), ("G", "H"))
        self.assertEqual(len({effect.key for effect in EFFECTS}), len(EFFECTS))

    def test_bass_and_treble_have_their_own_families(self):
        self.assertNotEqual(equalizer.BASS.family, equalizer.TREBLE.family)
        families = [effect.family for effect in EFFECTS if effect.family]
        self.assertEqual(families.count(equalizer.BASS.family), 1)
        self.assertEqual(families.count(equalizer.TREBLE.family), 1)

    def test_gain_goes_from_minus_20_to_20_starting_at_zero(self):
        parameter = equalizer.GAIN_PARAMETER
        self.assertEqual((parameter.minimum, parameter.maximum, parameter.default), (-20, 20, 0))
        self.assertTrue(parameter.slider)

    def test_negative_parameter_needs_a_slider(self):
        with self.assertRaises(EffectDefinitionError):
            EffectParameter("valor", "Valor", -5, 5, 0, SOURCE_ASKED)

    def test_form_shows_signed_value_in_db(self):
        form = build_effect_form(equalizer.BASS, equalizer.BASS.parameters, lambda values: None, lambda: None)
        field = form.current()
        self.assertTrue(field.slider)
        self.assertFalse(field.native)
        self.assertEqual(form.value_of(field), "0 dB")
        self.assertTrue(form.set_text("-6"))
        self.assertEqual(form.value_of(field), "-6 dB")
        self.assertTrue(form.set_text("20"))
        self.assertEqual(form.value_of(field), "+20 dB")
        self.assertFalse(form.set_text("21"))
        self.assertFalse(form.set_text("-21"))
        self.assertEqual(form.values[equalizer.GAIN], 20)


if __name__ == "__main__":
    unittest.main()
