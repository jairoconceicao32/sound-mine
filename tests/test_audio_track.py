import gc
import unittest
import weakref

import numpy as np

from src.models.audio_player import _Samples
from src.models.audio_track import AudioTrack, TrackError, concat, distinct_bytes, on_disk, spilled

BLOCK = 4


def ramp(frames: int, channels: int = 2) -> np.ndarray:
    values = np.arange(frames * channels, dtype=np.float32).reshape(frames, channels)
    return values


class AudioTrackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = ramp(10)
        self.track = AudioTrack.from_array(self.data, BLOCK)

    def test_split_in_blocks_keeps_audio(self):
        self.assertEqual(len(self.track), 10)
        self.assertEqual([len(block) for block in self.track.blocks], [4, 4, 2])
        np.testing.assert_array_equal(self.track.read(0, 10), self.data)

    def test_blocks_have_their_own_memory_and_are_read_only(self):
        self.assertFalse(any(np.shares_memory(block, self.data) for block in self.track.blocks))
        with self.assertRaises(ValueError):
            self.track.blocks[0][0, 0] = 1.0

    def test_read_across_blocks(self):
        np.testing.assert_array_equal(self.track.read(3, 9), self.data[3:9])
        np.testing.assert_array_equal(self.track.read(5, 5), self.data[5:5])

    def test_read_into_stops_at_the_end(self):
        out = np.full((6, 2), -1, dtype=np.float32)
        self.assertEqual(self.track.read_into(7, out), 3)
        np.testing.assert_array_equal(out[:3], self.data[7:])
        self.assertEqual(self.track.read_into(10, out), 0)

    def test_slice_shares_blocks_without_copy(self):
        part = self.track.slice(2, 9)
        np.testing.assert_array_equal(part.read(0, 7), self.data[2:9])
        self.assertTrue(part.owners() <= self.track.owners())

    def test_remove_insert_and_replace(self):
        other = AudioTrack.from_array(ramp(3) + 100, BLOCK)
        np.testing.assert_array_equal(self.track.remove(2, 6).read(0, 6),
                                      np.concatenate((self.data[:2], self.data[6:])))
        np.testing.assert_array_equal(self.track.insert(5, other).read(0, 13),
                                      np.concatenate((self.data[:5], ramp(3) + 100, self.data[5:])))
        np.testing.assert_array_equal(self.track.replace(1, 9, other).read(0, 5),
                                      np.concatenate((self.data[:1], ramp(3) + 100, self.data[9:])))

    def test_edits_do_not_change_the_original(self):
        self.track.remove(0, 5)
        self.track.insert(0, self.track)
        np.testing.assert_array_equal(self.track.read(0, 10), self.data)

    def test_mono_joined_with_stereo_becomes_stereo_without_copy(self):
        mono = AudioTrack.from_array(ramp(3, 1), BLOCK)
        joined = concat(self.track, mono)
        self.assertEqual(joined.channels, 2)
        np.testing.assert_array_equal(joined.read(10, 13), np.repeat(ramp(3, 1), 2, axis=1))
        self.assertTrue(mono.owners() <= joined.owners())

    def test_chunks_cover_a_range(self):
        pieces = list(self.track.chunks(3, 10))
        np.testing.assert_array_equal(np.concatenate(pieces), self.data[3:])

    def test_invalid_ranges_and_blocks_are_refused(self):
        for start, end in ((-1, 2), (3, 2), (0, 11)):
            with self.subTest(start=start, end=end), self.assertRaises(TrackError):
                self.track.slice(start, end)
        with self.assertRaises(TrackError):
            AudioTrack([np.zeros((3, 2), dtype=np.float64)])
        with self.assertRaises(TrackError):
            AudioTrack([np.zeros((3, 1), dtype=np.float32)], 2)

    def test_distinct_bytes_counts_shared_blocks_once(self):
        doubled = concat(self.track, self.track)
        self.assertEqual(distinct_bytes(self.track, doubled), self.data.nbytes)
        part = self.track.slice(1, 2)
        self.assertEqual(distinct_bytes(part), BLOCK * 2 * 4)

    def test_removed_blocks_are_released(self):
        first = weakref.ref(self.track.blocks[0].base)
        rest = self.track.remove(0, 4)
        del self.track
        gc.collect()
        self.assertIsNone(first())
        self.assertEqual(len(rest), 6)

    def test_empty_track(self):
        empty = AudioTrack()
        self.assertEqual(len(empty), 0)
        self.assertEqual(empty.read(0, 0).shape, (0, 2))
        self.assertEqual(len(concat(empty, self.track)), 10)


class SamplesTests(unittest.TestCase):
    def test_decoder_fills_fixed_blocks_without_copies(self):
        samples = _Samples(2, BLOCK)
        for start in range(0, 10, 3):
            samples.add(ramp(10)[start:start + 3])
        self.assertEqual(len(samples), 10)
        buffer = np.empty((10, 2), dtype=np.float32)
        self.assertEqual(samples.read_into(0, buffer), 10)
        np.testing.assert_array_equal(buffer, ramp(10))
        result = samples.result()
        self.assertEqual([len(block) for block in result.blocks], [4, 4, 2])
        self.assertEqual(result.blocks[-1].base.shape, (2, 2))
        np.testing.assert_array_equal(np.asarray(result), ramp(10))

    def test_any_part_can_be_read_before_and_after_the_end(self):
        samples = _Samples(2, BLOCK)
        samples.add(ramp(10))
        for finished in (False, True):
            if finished:
                samples.result()
            for start in range(12):
                for size in range(1, 12):
                    with self.subTest(finished=finished, start=start, size=size):
                        buffer = np.empty((size, 2), dtype=np.float32)
                        count = samples.read_into(start, buffer)
                        np.testing.assert_array_equal(buffer[:count], ramp(10)[start:start + size])
                        self.assertEqual(count, len(ramp(10)[start:start + size]))

    def test_empty_decoder_gives_no_audio(self):
        self.assertIsNone(_Samples(2, BLOCK).result())


class GainTests(unittest.TestCase):
    def setUp(self):
        self.data = np.random.default_rng(3).uniform(-0.5, 0.5, (100, 2)).astype(np.float32)
        plain = AudioTrack.from_array(self.data, 30)
        self.track = plain.replace(20, 70, plain.slice(20, 70).scaled(1.25))
        self.expected = self.data.copy()
        self.expected[20:70] *= np.float32(1.25)

    def test_every_way_of_reading_applies_the_gain(self):
        buffer = np.empty((60, 2), dtype=np.float32)
        self.assertEqual(self.track.read_into(10, buffer), 60)
        np.testing.assert_array_equal(buffer, self.expected[10:70])
        np.testing.assert_array_equal(self.track.read(10, 90), self.expected[10:90])
        np.testing.assert_array_equal(self.track.scratch(10, 90), self.expected[10:90])
        np.testing.assert_array_equal(self.track[10:90], self.expected[10:90])
        np.testing.assert_array_equal(np.concatenate(list(self.track.chunks(10, 90))), self.expected[10:90])
        np.testing.assert_array_equal(np.asarray(self.track), self.expected)

    def test_edits_keep_the_gain(self):
        np.testing.assert_array_equal(np.asarray(self.track.remove(30, 50)), np.delete(self.expected, slice(30, 50), 0))
        other = AudioTrack.from_array(self.data[:10])
        np.testing.assert_array_equal(np.asarray(self.track.insert(40, other)),
                                      np.insert(self.expected, 40, self.data[:10], 0))

    def test_mono_track_with_gain_becomes_stereo(self):
        mono = AudioTrack.from_array(self.data[:, :1], 30).scaled(0.5)
        np.testing.assert_array_equal(np.asarray(mono.with_channels(2)),
                                      np.repeat(self.data[:, :1] * np.float32(0.5), 2, axis=1))

    def test_copy_moved_to_disk_keeps_the_gain(self):
        moved = spilled(self.track)
        self.assertTrue(on_disk(moved))
        np.testing.assert_array_equal(np.asarray(moved), self.expected)

    def test_original_samples_are_not_changed(self):
        plain = AudioTrack.from_array(self.data, 30)
        plain.scaled(2.0).read(0, 100)
        np.testing.assert_array_equal(np.asarray(plain), self.data)


if __name__ == "__main__":
    unittest.main()
