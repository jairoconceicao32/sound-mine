import ctypes
import unittest
from unittest import mock

from src.models import memory_budget
from src.models.memory_budget import available_memory_bytes, memory_limit_bytes


class MemoryBudgetTests(unittest.TestCase):
    def test_manual_limit_does_not_query_windows(self):
        with mock.patch.object(memory_budget, "available_memory_bytes") as query:
            self.assertEqual(memory_limit_bytes(512), 512 * 1024 ** 2)
        query.assert_not_called()

    def test_automatic_limit_adapts_to_low_and_high_memory(self):
        for available in (0, 128 * 1024 ** 2, 16 * 1024 ** 3):
            with self.subTest(available=available), mock.patch.object(
                memory_budget, "available_memory_bytes", return_value=available
            ):
                self.assertEqual(memory_limit_bytes(0), available // 2)

    def test_automatic_without_large_files_is_fixed_and_does_not_query_windows(self):
        with mock.patch.object(memory_budget, "available_memory_bytes") as query:
            self.assertEqual(memory_limit_bytes(0, large_file_editing=False), 1024 ** 3)
            self.assertEqual(memory_limit_bytes(512, large_file_editing=False), 512 * 1024 ** 2)
        query.assert_not_called()

    def test_failed_query_preserves_the_previous_default(self):
        with mock.patch.object(memory_budget, "available_memory_bytes", return_value=None):
            self.assertEqual(memory_limit_bytes(0), 1024 ** 3)

    def test_windows_query_respects_physical_commit_and_address_space(self):
        for available in ((8, 3, 16), (2, 8, 16), (8, 16, 1), (0, 8, 16)):
            def query(pointer):
                status = ctypes.cast(pointer, ctypes.POINTER(memory_budget._MemoryStatus)).contents
                self.assertEqual(status.length, 64)
                status.available_physical, status.available_commit, status.available_virtual = available
                return 1

            with self.subTest(available=available), mock.patch.object(ctypes, "WinDLL") as library:
                library.return_value.GlobalMemoryStatusEx.side_effect = query
                self.assertEqual(available_memory_bytes(), min(available))

    def test_windows_failure_returns_no_estimate(self):
        with mock.patch.object(ctypes, "WinDLL") as library:
            library.return_value.GlobalMemoryStatusEx.return_value = 0
            self.assertIsNone(available_memory_bytes())

    def test_unavailable_library_returns_no_estimate(self):
        with mock.patch.object(ctypes, "WinDLL", side_effect=OSError):
            self.assertIsNone(available_memory_bytes())


if __name__ == "__main__":
    unittest.main()
