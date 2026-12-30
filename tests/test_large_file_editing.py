import dataclasses
import gc
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from src.models import audio_buffer, audio_edit, audio_player, memory_budget
from src.models.audio_buffer import DISK_FULL, Allocation, StorageError, ram_bytes
from src.models.audio_track import AudioTrack, on_disk, owner_of, spilled
from src.models.audio_edit import EditError
from src.models.audio_player import AudioPlayer
from src.models.effects import echo as echo_module
from src.models.effects import engine, progress
from src.models.effects.fade import FADE_OUT
from src.models.effects.volume import UP, adjust, original_levels
from src.models.effects.volume import original_levels as volume_levels
from tests.test_audio_output import HEADSET, SPEAKERS, Clock, FakeBackend
from tests.test_audio_player import RATE, loading_from

MEGABYTE = 1024 * 1024
LIMIT_MB = 5


def tone(frames: int) -> np.ndarray:
    return np.full((frames, 2), 0.25, dtype=np.float32)


def fake_load(path, memory_mb, rate):
    return tone(rate * 10), rate


def setUpModule() -> None:
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    unittest.addModuleCleanup(folder.cleanup)
    patcher = mock.patch.object(tempfile, "tempdir", folder.name)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def temp_files() -> set[str]:
    return set(os.listdir(tempfile.gettempdir()))


class BufferTests(unittest.TestCase):
    def test_without_allocation_arrays_stay_in_memory(self):
        array = audio_buffer.empty((10, 2))
        self.assertFalse(on_disk(array))
        self.assertEqual(ram_bytes(array), 80)

    def test_allocation_keeps_memory_while_it_fits(self):
        allocation = Allocation(0, 100, True)
        with audio_buffer.allocating(allocation):
            self.assertFalse(on_disk(audio_buffer.zeros((10, 2))))
            self.assertTrue(on_disk(audio_buffer.zeros((10, 2))))

    def test_disk_copy_is_zeroed_readable_and_not_counted(self):
        with audio_buffer.allocating(Allocation(0, 0, True)):
            zeros = audio_buffer.zeros((1000, 2))
            copied = audio_buffer.copy(tone(1000))
        self.assertTrue(on_disk(zeros) and on_disk(copied))
        self.assertEqual(float(np.abs(zeros).max()), 0.0)
        np.testing.assert_array_equal(copied, tone(1000))
        self.assertEqual(ram_bytes(copied[10:20]), 0)

    def test_disk_not_allowed_stays_in_memory(self):
        with audio_buffer.allocating(Allocation(0, 0, False)):
            self.assertFalse(on_disk(audio_buffer.empty((1000, 2))))

    def test_temporary_file_disappears_when_released(self):
        before = temp_files()
        with audio_buffer.allocating(Allocation(0, 0, True)):
            array = audio_buffer.zeros((1000, 2))
        created = temp_files() - before
        self.assertEqual(len(created), 1)
        del array
        gc.collect()
        self.assertEqual(temp_files() & created, set())

    def test_disk_reserve_is_respected(self):
        usage = mock.Mock(free=audio_buffer.DISK_RESERVE_BYTES)
        with mock.patch.object(audio_buffer.shutil, "disk_usage", return_value=usage), \
                self.assertRaises(StorageError) as caught:
            audio_buffer.disk_array((1000, 2))
        self.assertEqual(caught.exception.reason, DISK_FULL[0])

    def test_temporary_folder_failure_is_reported(self):
        with mock.patch.object(audio_buffer.tempfile, "TemporaryFile", side_effect=PermissionError(13, "x")), \
                self.assertRaises(StorageError) as caught:
            audio_buffer.disk_array((1000, 2))
        self.assertEqual(caught.exception.reason, audio_buffer.STORE_FAILED[0])


class FlushTests(unittest.TestCase):
    def test_disk_copy_is_flushed_in_pieces_without_numpy_flush(self):
        stored = audio_buffer.disk_array((3 * audio_buffer.FLUSH_BYTES // 8 + 10, 2))
        stored[...] = 0.5
        calls = []

        def flush_view(address, size):
            calls.append((address, size))
            return 1

        with mock.patch.object(audio_buffer, "_flush_view", return_value=flush_view), \
                mock.patch.object(np.memmap, "flush") as numpy_flush:
            audio_buffer.flush(stored)
        numpy_flush.assert_not_called()
        self.assertEqual(sum(size for _, size in calls), stored.nbytes)
        self.assertEqual(calls[0][0], stored.ctypes.data)
        self.assertTrue(all(size <= audio_buffer.FLUSH_BYTES for _, size in calls))

    def test_windows_failure_falls_back_to_numpy_flush(self):
        stored = audio_buffer.disk_array((100, 2))
        with mock.patch.object(audio_buffer, "_flush_view", return_value=lambda address, size: 0), \
                mock.patch.object(np.memmap, "flush") as numpy_flush, self.assertLogs(audio_buffer.logger):
            audio_buffer.flush(stored)
        numpy_flush.assert_called_once()

    def test_memory_arrays_are_not_flushed(self):
        with mock.patch.object(audio_buffer, "_flush_view") as flush_view:
            audio_buffer.flush(np.zeros((10, 2), dtype=np.float32))
        flush_view.assert_not_called()


class ArenaAndCancelTests(unittest.TestCase):
    def test_small_disk_blocks_share_one_temporary_file(self):
        allocation = Allocation(0, 0, True)
        with audio_buffer.allocating(allocation):
            blocks = [audio_buffer.empty((1000, 2)) for _ in range(20)]
        roots = {id(audio_buffer.mapped_file(block).base) for block in blocks}
        self.assertTrue(all(on_disk(block) for block in blocks))
        self.assertEqual(len({id(owner_of(block)) for block in blocks}), 1)
        blocks[3][...] = 0.25
        self.assertTrue(np.all(blocks[2] == 0) and np.all(blocks[4] == 0))
        self.assertTrue(roots)

    def test_large_disk_block_gets_its_own_file(self):
        arena = audio_buffer.DiskArena()
        big = arena.take((audio_buffer.ARENA_BYTES // 8 + 1, 2))
        small = arena.take((10, 2))
        self.assertIsNot(owner_of(big), owner_of(small))

    def test_spill_reports_each_block_and_can_be_canceled(self):
        track = AudioTrack.from_array(tone(50_000), 5_000)
        reports = []
        spilled(track, None, reports.append)
        self.assertGreaterEqual(len(reports), 10)
        self.assertEqual(reports, sorted(reports))
        self.assertAlmostEqual(reports[-1], 1.0)

        def cancel(fraction):
            if fraction > 0.2:
                raise progress.Canceled()

        before = temp_files()
        with self.assertRaises(progress.Canceled):
            spilled(track, None, cancel)
        gc.collect()
        self.assertEqual(temp_files() - before, set())

    def test_effect_blocks_on_disk_are_not_copied_again(self):
        data = AudioTrack.from_array(tone(20_000), 5_000)
        values = {"echo_delay": 100, "echo_percent": 50}
        with mock.patch.object(echo_module, "BLOCK_FRAMES", 4_000), \
                audio_buffer.allocating(Allocation(0, 0, True)), \
                mock.patch.object(audio_buffer, "copy", wraps=audio_buffer.copy) as copy:
            candidate, _ = engine.apply(echo_module.ECHO, data, 1000, 0, len(data), values)
        copy.assert_not_called()
        self.assertTrue(on_disk(candidate.slice(0, 4_000)))

    def test_full_arena_is_written_and_released_before_the_next(self):
        arena = audio_buffer.DiskArena()
        with mock.patch.object(audio_buffer, "ARENA_BYTES", 8000), \
                mock.patch.object(audio_buffer, "release", wraps=audio_buffer.release) as release:
            first = arena.take((500, 2))
            second = arena.take((500, 2))
            release.assert_not_called()
            third = arena.take((500, 2))
        release.assert_called_once()
        self.assertIs(owner_of(first), owner_of(second))
        self.assertIsNot(owner_of(second), owner_of(third))

    def test_allocation_end_writes_and_releases_the_last_arena(self):
        with mock.patch.object(audio_buffer, "release", wraps=audio_buffer.release) as release:
            with audio_buffer.allocating(Allocation(0, 0, True)):
                block = audio_buffer.empty((1000, 2))
                block[...] = 0.5
            release.assert_called_once()
        self.assertTrue(np.all(block == 0.5))

    def test_flush_waits_until_the_temporary_file_is_written(self):
        stored = audio_buffer.disk_array((1000, 2))
        with mock.patch.object(audio_buffer, "_wait_written") as wait:
            audio_buffer.flush(stored[10:20])
        wait.assert_called_once()
        self.assertIsNotNone(audio_buffer._storage_file(stored[10:20]))

    def test_peak_check_releases_disk_blocks_as_it_goes(self):
        with mock.patch.object(audio_buffer, "ARENA_BYTES", 8000), audio_buffer.allocating(Allocation(0, 0, True)):
            blocks = [audio_buffer.empty((500, 2)) for _ in range(6)]
        for block in blocks:
            block[...] = 0.5
        with mock.patch.object(audio_buffer, "release") as release:
            engine._protect_blocks(blocks, 1.0)
        self.assertEqual(release.call_count, 3)

    def test_loud_result_on_disk_is_scaled_and_released(self):
        with mock.patch.object(audio_buffer, "ARENA_BYTES", 8000), audio_buffer.allocating(Allocation(0, 0, True)):
            blocks = [audio_buffer.empty((500, 2)) for _ in range(4)]
        for block in blocks:
            block[...] = 2.0
        with mock.patch.object(audio_buffer, "release", wraps=audio_buffer.release) as release:
            engine._protect_blocks(blocks, 0.5)
        self.assertEqual(release.call_count, 4)
        self.assertAlmostEqual(max(engine.peak(block) for block in blocks), engine.PEAK_LIMIT, places=6)

    def test_echo_reports_progress_for_each_output_block(self):
        reports = []
        with mock.patch.object(echo_module, "BLOCK_FRAMES", 1000), progress.reporting(reports.append):
            echo_module.echo(tone(10_000), 1000, {"echo_delay": 100, "echo_percent": 50})
        self.assertGreaterEqual(len(reports), 10)


class SystemRoomTests(unittest.TestCase):
    def status(self, total: int, available: int):
        return mock.Mock(total_physical=total, available_physical=available,
                         available_commit=available * 2, available_virtual=available * 4)

    def test_room_keeps_windows_at_most_at_50_percent(self):
        self.assertEqual(memory_budget.SYSTEM_CEILING, 0.5)
        with mock.patch.object(memory_budget, "_memory_status", return_value=self.status(1000, 600)):
            self.assertEqual(memory_budget.system_room_bytes(), 100)

    def test_room_is_negative_when_windows_is_already_above(self):
        with mock.patch.object(memory_budget, "_memory_status", return_value=self.status(1000, 100)):
            self.assertEqual(memory_budget.system_room_bytes(), -400)

    def test_unknown_status_gives_no_room_information(self):
        with mock.patch.object(memory_budget, "_memory_status", return_value=None):
            self.assertIsNone(memory_budget.system_room_bytes())

    def test_allocation_uses_disk_when_windows_has_no_room(self):
        with audio_buffer.allocating(Allocation(0, 10 ** 9, True, lambda: 100)):
            self.assertTrue(on_disk(audio_buffer.empty((1000, 2))))


class PlayerDiskCase(unittest.TestCase):
    def setUp(self) -> None:
        arena = mock.patch.object(audio_buffer, "ARENA_BYTES", MEGABYTE)
        arena.start()
        self.addCleanup(arena.stop)
        room = mock.patch.object(audio_player, "system_room_bytes", return_value=10 ** 12)
        room.start()
        self.addCleanup(room.stop)
        self.outputs = mock.Mock()
        self.outputs.rate.return_value = RATE
        self.outputs.register.return_value = True
        self.loads = 0
        self.patch_loading(fake_load)

    def patch_loading(self, load) -> None:
        def counted(path, memory_mb, rate):
            self.loads += 1
            return load(path, memory_mb, rate)

        patcher = mock.patch.object(audio_player, "AudioLoading", loading_from(counted))
        patcher.start()
        self.addCleanup(patcher.stop)

    def player(self, large_file_editing: bool) -> AudioPlayer:
        player = AudioPlayer(Path("musica.wav"), LIMIT_MB, self.outputs, large_file_editing)
        player.wait_loaded()
        return player


class PlayerDiskTests(PlayerDiskCase):
    def test_automatic_memory_depends_on_large_file_editing(self):
        with mock.patch.object(memory_budget, "available_memory_bytes", return_value=8 * 1024 ** 3):
            unchecked = AudioPlayer(Path("musica.wav"), 0, self.outputs, False)
            checked = AudioPlayer(Path("musica.wav"), 0, self.outputs, True)
        self.assertEqual(unchecked._memory_limit(), 1024 ** 3)
        self.assertEqual(checked._memory_limit(), 4 * 1024 ** 3)

    def insert(self, player: AudioPlayer, seconds: int) -> None:
        other = tone(RATE * seconds)
        player.edit(lambda data, cursor, marked: audio_edit.insert(data, other, len(data)),
                    lambda levels, cursor, marked: audio_edit.insert(
                        levels, original_levels(len(other)), len(levels))[0])

    def whole_effect(self, player: AudioPlayer) -> None:
        with player.allocation():
            candidate = np.asarray(player.data) * np.float32(0.5)
        player.apply_effect(candidate)

    def test_small_insert_reuses_blocks_and_keeps_saved_copy(self):
        for checked in (False, True):
            with self.subTest(checked=checked):
                player = self.player(checked)
                self.insert(player, 1)
                self.assertIsNotNone(player._saved)
                self.assertTrue(player.data.owners() >= player._saved.owners())

    def test_unchecked_refuses_as_before(self):
        player = self.player(False)
        with self.assertRaises(EditError):
            self.insert(player, 10)
        self.assertFalse(player.has_changes)

    def test_checked_sends_only_new_blocks_to_disk(self):
        player = self.player(True)
        self.insert(player, 10)
        self.assertIsNotNone(player._saved)
        self.assertFalse(on_disk(player.data.slice(0, RATE * 10)))
        self.assertTrue(on_disk(player.data.slice(RATE * 10, RATE * 20)))
        np.testing.assert_array_equal(player.data[RATE * 20 - 5:], tone(5))
        player.undo()
        self.assertFalse(player.loading)
        self.assertFalse(player.has_changes)

    def test_whole_effect_releases_saved_copy(self):
        player = self.player(True)
        self.whole_effect(player)
        self.assertIsNone(player._saved)
        self.assertTrue(player.has_changes)

    def test_undo_reopens_saved_file_when_copy_was_released(self):
        player = self.player(True)
        self.whole_effect(player)
        player.undo()
        self.assertTrue(player.loading)
        player.wait_loaded()
        self.assertEqual(self.loads, 2)
        self.assertFalse(player.has_changes)
        self.assertEqual(len(player.data), RATE * 10)
        self.assertEqual(player.levels.shape, (RATE * 10,))

    def test_undo_keeps_audio_when_saved_file_cannot_be_opened(self):
        player = self.player(True)
        self.whole_effect(player)
        edited = player.data
        error = audio_player.AudioLoadError("O arquivo não foi encontrado.")
        with mock.patch.object(audio_player, "AudioLoading", side_effect=error), \
                self.assertRaises(EditError) as caught:
            player.undo()
        self.assertEqual(caught.exception.reason, "O arquivo não foi encontrado.")
        self.assertIs(player.data, edited)
        self.assertTrue(player.has_changes)

    def test_reload_watchers_hear_every_load(self):
        player = AudioPlayer(Path("musica.wav"), LIMIT_MB, self.outputs, True)
        heard = []
        player.watch_loads(heard.append)
        player.wait_loaded()
        self.whole_effect(player)
        player.undo()
        player.wait_loaded()
        self.assertEqual(heard, [None, None])

    def test_disk_copy_is_released_on_undo_and_close(self):
        player = self.player(True)
        before = temp_files()
        self.insert(player, 10)
        self.assertTrue(temp_files() - before)
        player.undo()
        gc.collect()
        self.assertEqual(temp_files() - before, set())
        self.insert(player, 10)
        player.close()
        self.outputs.reset_mock()
        del player
        gc.collect()
        self.assertEqual(temp_files() - before, set())

    def test_prepared_effect_goes_to_disk_before_applying(self):
        player = self.player(True)
        candidate = tone(len(player.data) * 2)
        levels = volume_levels(len(candidate))
        reports = []
        prepared = player.prepare_effect(candidate, levels, reports.append)
        self.assertTrue(on_disk(prepared))
        self.assertEqual(reports[-1], 1.0)
        with mock.patch.object(audio_player, "spilled", wraps=audio_player.spilled) as spill:
            player.apply_effect(prepared, levels)
        spill.assert_not_called()
        self.assertIs(player.data, prepared)
        np.testing.assert_array_equal(np.asarray(player.data), candidate)

    def small_change(self, player: AudioPlayer) -> AudioTrack:
        return player.data.replace(0, RATE, AudioTrack.from_array(tone(RATE) * np.float32(0.5)))

    def test_crowded_windows_releases_copies_after_effect(self):
        player = self.player(True)
        player._data = player._saved = AudioTrack.from_array(np.asarray(player.data), RATE)
        with mock.patch.object(audio_player, "system_room_bytes", return_value=-1):
            player.apply_effect(self.small_change(player), player.levels, "eco", "eco")
        self.assertIsNone(player._saved)
        self.assertEqual(player.effect_conflict("eco", "super_eco", 0, len(player.data))[0], audio_player.SUBSTITUTION_NO_DATA)
        player.undo()
        self.assertEqual(self.loads, 2)
        np.testing.assert_array_equal(np.asarray(player.data), fake_load(None, 0, RATE)[0])

    def test_windows_with_room_keeps_copies_after_effect(self):
        player = self.player(True)
        player.apply_effect(self.small_change(player), player.levels, "eco", "eco")
        self.assertIsNotNone(player._saved)
        self.assertEqual(player.effect_conflict("eco", "super_eco", 0, len(player.data))[0], audio_player.SUBSTITUTION_READY)

    def test_unchecked_never_releases_copies_after_effect(self):
        player = self.player(False)
        with mock.patch.object(audio_player, "system_room_bytes", return_value=-1):
            player.apply_effect(self.small_change(player), player.levels, "eco", "eco")
        self.assertIsNotNone(player._saved)

    def test_prepare_does_not_change_the_player(self):
        player = self.player(True)
        data, saved = player.data, player._saved
        with player.allocation():
            candidate = np.asarray(player.data) * np.float32(0.5)
        player.prepare_effect(candidate, player.levels)
        self.assertIs(player.data, data)
        self.assertIs(player._saved, saved)

    def test_prepare_refuses_effect_that_does_not_fit_without_disk(self):
        player = self.player(False)
        candidate = tone(len(player.data) * 2)
        with self.assertRaises(EditError):
            player.prepare_effect(candidate, volume_levels(len(candidate)))

    def test_effect_counts_current_audio_and_goes_to_disk(self):
        player = self.player(True)
        data = player.data
        values = {parameter.name: parameter.default for parameter in FADE_OUT.parameters}
        faded = values["duracao"] * RATE
        with player.allocation():
            candidate, _ = engine.apply(FADE_OUT, data, RATE, 0, len(data), values)
        self.assertTrue(on_disk(candidate.slice(len(data) - faded, len(data))))
        self.assertEqual(candidate.slice(0, len(data) - faded).owners(),
                         data.slice(0, len(data) - faded).owners())

    def test_windows_ceiling_sends_new_blocks_to_disk(self):
        player = self.player(True)
        other = tone(RATE)
        with mock.patch.object(audio_player, "system_room_bytes", return_value=MEGABYTE // 10):
            player.edit(lambda data, cursor, marked: audio_edit.overlay(data, other, 0, 100, 50))
        self.assertTrue(on_disk(player.data.slice(0, RATE)))
        self.assertFalse(on_disk(player.data.slice(RATE * 2, RATE * 3)))

    def test_effects_on_unchecked_player_stay_in_memory(self):
        player = self.player(False)
        with player.allocation():
            candidate, _ = adjust(player.data[:RATE], player.levels[:RATE], RATE, 0, RATE, UP)
        self.assertFalse(on_disk(candidate))

    def test_full_disk_gives_clear_edit_error(self):
        player = self.player(True)
        with mock.patch.object(audio_buffer, "disk_array", side_effect=StorageError(*DISK_FULL)), \
                self.assertRaises(EditError) as caught:
            self.insert(player, 10)
        self.assertEqual(caught.exception.reason, DISK_FULL[0])
        self.assertFalse(player.has_changes)


class EarlyRefusalTests(PlayerDiskCase):
    FRAMES = 3 * MEGABYTE // 2 // 8

    def opened(self, frames: int) -> AudioPlayer:
        self.patch_loading(lambda path, memory_mb, rate: (tone(frames), rate))
        return self.player(False)

    def result_of(self, player: AudioPlayer, replacing: bool = False) -> AudioTrack:
        base = player.before_effect("eco")[0] if replacing else player.data
        with player.allocation(replacing):
            audio_buffer.expect(base.shape)
            return AudioTrack.wrap(audio_buffer.copy(np.asarray(base.scratch(0, len(base)))))

    def with_kept_copy(self) -> AudioPlayer:
        player = self.opened(self.FRAMES)
        player.apply_effect(self.result_of(player))
        player.apply_effect(self.result_of(player), player.levels, "eco", "eco")
        self.assertIsNotNone(player._before_effect)
        return player

    def test_effect_that_does_not_fit_is_refused_before_processing(self):
        player = self.opened(3 * MEGABYTE // 8)
        process = mock.Mock()
        effect = dataclasses.replace(FADE_OUT, process=process, region=None)
        with player.allocation(), self.assertRaises(StorageError) as caught:
            engine.apply(effect, player.data, RATE, 0, len(player.data), {"duracao": 1})
        process.assert_not_called()
        self.assertEqual(caught.exception.reason, audio_player.EDIT_MEMORY_MESSAGE)

    def test_background_that_does_not_fit_keeps_the_audio(self):
        player = self.opened(3 * MEGABYTE // 8)
        with mock.patch.object(audio_buffer, "empty") as empty, self.assertRaises(EditError) as caught:
            player.edit(lambda data, cursor, marked: audio_edit.overlay(data, data, 0, 100, 50))
        empty.assert_not_called()
        self.assertEqual(caught.exception.reason, audio_player.EDIT_MEMORY_MESSAGE)
        self.assertFalse(player.has_changes)

    def test_copy_for_substitution_is_released_when_memory_is_short(self):
        player = self.with_kept_copy()
        candidate = self.result_of(player)
        self.assertIsNone(player._before_effect)
        player.start_preview(candidate, 0, len(candidate))
        player.stop_preview()
        self.assertEqual(player.effect_conflict("eco", "super_eco", 0, len(player.data)),
                         (audio_player.SUBSTITUTION_NO_DATA, "eco"))

    def test_copy_is_kept_when_memory_is_enough(self):
        player = self.with_kept_copy()
        with player.allocation():
            audio_buffer.expect((1000, 2))
        self.assertIsNotNone(player._before_effect)

    def test_copy_is_kept_when_releasing_it_is_not_enough(self):
        player = self.with_kept_copy()
        with player.allocation(), self.assertRaises(StorageError):
            audio_buffer.expect((self.FRAMES * 3, 2))
        self.assertIsNotNone(player._before_effect)

    def test_copy_is_never_released_during_substitution(self):
        player = self.with_kept_copy()
        with self.assertRaises(StorageError):
            self.result_of(player, replacing=True)
        self.assertIsNotNone(player._before_effect)
        with self.assertRaises(EditError):
            player.start_preview(tone(self.FRAMES), 0, self.FRAMES, replacing=True)
        self.assertIsNotNone(player._before_effect)


if __name__ == "__main__":
    unittest.main()
