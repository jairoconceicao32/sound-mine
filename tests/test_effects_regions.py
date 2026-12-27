import unittest

import numpy as np
import wx

from src.controllers import effects_menu
from src.models import audio_edit
from src.models.audio_edit import EditError
from src.models.audio_player import (
    REPEATED,
    REPEATED_PARTS,
    REPEATED_SAVED,
    SUBSTITUTION_NONE,
    SUBSTITUTION_NOT_LAST,
    SUBSTITUTION_PARTIAL,
    SUBSTITUTION_READY,
)
from src.models.effects.catalog import EFFECTS
from src.models.effects.regions import EffectRegion, follow
from src.models.effects.volume import original_levels
from src.models.selection import Selection
from src.view.confirm_screen import ConfirmScreen
from src.view.editor_screen import EditorScreen
from src.view.preview_screen import PreviewScreen
from tests.test_effect_preview import make_player
from tests.test_effects_substitution import ECHO, REVERB, SUPER_ECHO, save
from tests.test_exit_flow import ScreenFlowCase, flush

_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


def spans(regions) -> list[tuple[int, int]]:
    return [(region.start, region.end) for region in regions]


class FollowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.regions = (EffectRegion(1, "eco", "eco", 10, 20),)

    def follow(self, operation) -> list[tuple[int, int]]:
        return spans(follow(self.regions, 100, operation))

    def test_removal_before_moves_the_region(self):
        self.assertEqual(self.follow(lambda track: audio_edit.remove_before(track, 5)[0]), [(5, 15)])

    def test_removal_after_keeps_the_region(self):
        self.assertEqual(self.follow(lambda track: audio_edit.remove_after(track, 50)[0]), [(10, 20)])

    def test_removing_the_region_forgets_it(self):
        self.assertEqual(self.follow(lambda track: audio_edit.remove_selection(track, Selection(8, 25))[0]), [])

    def test_removing_the_middle_joins_the_rest(self):
        self.assertEqual(self.follow(lambda track: audio_edit.remove_selection(track, Selection(12, 15))[0]),
                         [(10, 17)])

    def test_inserted_audio_has_no_effect(self):
        insert = lambda position: lambda track: audio_edit.insert(track, original_levels(30), position)[0]
        self.assertEqual(self.follow(insert(0)), [(40, 50)])
        self.assertEqual(self.follow(insert(100)), [(10, 20)])
        self.assertEqual(self.follow(insert(15)), [(10, 15), (45, 50)])


class ConflictTests(unittest.TestCase):
    def setUp(self) -> None:
        self.player = make_player(self)
        self.length = len(self.player.data)
        self.tenth = self.length // 10

    def apply(self, start: int, end: int, effect_id: str = "eco", replacing: bool = False) -> None:
        base = self.player.before_effect("eco")[0] if replacing else self.player.data
        self.player.apply_effect(np.asarray(base) * np.float32(0.9), None, "eco", effect_id, replacing,
                                 (start * self.tenth, end * self.tenth))

    def state(self, start: int, end: int, effect_id: str = "eco") -> str:
        return self.player.effect_conflict("eco", effect_id, start * self.tenth, end * self.tenth)[0]

    def whole(self, effect_id: str = "eco") -> str:
        return self.player.effect_conflict("eco", effect_id, 0, len(self.player.data))[0]

    def test_other_region_is_free_for_the_whole_family(self):
        self.apply(1, 2)
        for effect_id in ("eco", "super_eco"):
            self.assertEqual(self.state(2, 3, effect_id), SUBSTITUTION_NONE)
            self.assertEqual(self.state(0, 1, effect_id), SUBSTITUTION_NONE)

    def test_same_or_overlapping_region_is_repeated(self):
        self.apply(2, 4)
        for start, end in ((2, 4), (3, 5), (1, 3), (1, 6)):
            with self.subTest(start=start, end=end):
                self.assertEqual(self.state(start, end), REPEATED)

    def test_whole_audio_after_regions_offers_undo(self):
        self.apply(1, 2)
        self.apply(4, 5)
        self.assertEqual(self.whole(), REPEATED_PARTS)

    def test_whole_audio_repeated_is_refused(self):
        self.player.apply_effect(np.asarray(self.player.data) * np.float32(0.9), None, "eco", "eco")
        self.assertEqual(self.whole(), REPEATED)

    def test_saved_effect_cannot_be_undone(self):
        self.apply(1, 2)
        save(self.player)
        self.apply(4, 5)
        self.assertEqual(self.state(1, 2), REPEATED_SAVED)
        self.assertEqual(self.state(4, 5), REPEATED)
        self.assertEqual(self.whole(), REPEATED_SAVED)

    def test_saved_effect_removed_later_still_blocks_the_offer(self):
        self.apply(1, 2)
        save(self.player)
        self.player.mark(self.tenth)
        self.player.mark(2 * self.tenth)
        self.player.edit(lambda data, cursor, chosen: audio_edit.remove_selection(data, chosen),
                         lambda levels, cursor, chosen: audio_edit.remove_selection(levels, chosen)[0])
        self.assertEqual(self.player.effect_regions, ())
        self.apply(4, 5)
        self.assertEqual(self.whole(), REPEATED_SAVED)

    def test_undo_restores_the_saved_regions(self):
        self.apply(1, 2)
        save(self.player)
        self.apply(4, 5)
        self.player.undo()
        self.assertEqual(spans(self.player.effect_regions), [(self.tenth, 2 * self.tenth)])

    def test_substitution_needs_the_whole_region(self):
        self.apply(2, 4)
        self.assertEqual(self.state(2, 4, "super_eco"), SUBSTITUTION_READY)
        self.assertEqual(self.state(1, 5, "super_eco"), SUBSTITUTION_READY)
        self.assertEqual(self.state(3, 5, "super_eco"), SUBSTITUTION_PARTIAL)

    def test_substitution_keeps_other_regions(self):
        self.apply(1, 2)
        self.apply(4, 5)
        self.apply(4, 5, "super_eco", replacing=True)
        self.assertEqual([(region.effect_id, region.start // self.tenth) for region in self.player.effect_regions],
                         [("eco", 1), ("super_eco", 4)])

    def test_earlier_region_cannot_be_replaced(self):
        self.apply(1, 2)
        self.apply(4, 5)
        self.assertEqual(self.state(1, 2, "super_eco"), SUBSTITUTION_NOT_LAST)
        self.assertEqual(self.whole("super_eco"), SUBSTITUTION_NOT_LAST)

    def test_failed_edit_keeps_regions(self):
        self.apply(1, 2)
        before = self.player.effect_regions
        with self.assertRaises(EditError):
            self.player.edit(lambda data, cursor, chosen: audio_edit.remove_before(data, 0),
                             lambda levels, cursor, chosen: audio_edit.remove_before(levels, 0)[0])
        self.assertEqual(self.player.effect_regions, before)

    def test_invalid_region_is_refused(self):
        with self.assertRaises(EditError):
            self.player.apply_effect(self.player.data, None, "eco", "eco", region=(0, self.length + 1))


class RegionFlowTests(ScreenFlowCase):
    def setUp(self) -> None:
        super().setUp()
        self.player = make_player(self)
        self.original = self.player.data
        self.tenth = len(self.original) // 10
        self.open_menu(effects_menu.build_effects_menu(self.manager, self.player, (ECHO, SUPER_ECHO, REVERB)))

    def open_menu(self, menu) -> None:
        self.menu_screen = EditorScreen(self.manager.parent, self.manager, menu, self.player)
        self.manager.push(self.menu_screen)
        flush()

    def select(self, start: int, end: int) -> None:
        self.player.cancel_selection()
        self.player.mark(start * self.tenth)
        self.player.mark(end * self.tenth)

    def apply_preview(self) -> None:
        self.assertIsInstance(self.manager.current, PreviewScreen)
        self.press(wx.WXK_ESCAPE)
        self.press(wx.WXK_RETURN)
        flush()
        self.log.clear()

    def test_same_effect_in_two_regions(self):
        for start, end in ((1, 2), (4, 5)):
            self.select(start, end)
            self.letter("E")
            self.apply_preview()
        expected = np.array(self.original)
        for start, end in ((1, 2), (4, 5)):
            expected[start * self.tenth:end * self.tenth] *= np.float32(1.5)
        np.testing.assert_allclose(self.player.data, expected, rtol=1e-6)

    def test_repeated_region_is_refused(self):
        self.select(1, 3)
        self.letter("E")
        self.apply_preview()
        data = self.player.data
        self.select(2, 4)
        self.letter("E")
        self.assertIn(f"fala: {effects_menu.already_applied_to_region_message('Eco')}", self.log)
        self.assertIs(self.player.data, data)
        self.assertIs(self.manager.current, self.menu_screen)

    def ask_whole(self) -> None:
        self.select(1, 2)
        self.letter("E")
        self.apply_preview()
        self.letter("E")
        self.assertIsInstance(self.manager.current, ConfirmScreen)
        self.assertEqual(self.manager.current.selected, effects_menu.CANCEL_LABEL)
        self.assertIn(f"fala: {effects_menu.undo_question('Eco')}", self.log)

    def test_whole_audio_offers_undo_and_then_applies(self):
        self.ask_whole()
        self.press(wx.WXK_UP)
        self.press(wx.WXK_RETURN)
        flush()
        self.assertIs(self.manager.current, self.menu_screen)
        self.assertIs(self.player.data, self.original)
        self.assertTrue(any(effects_menu.undone_message("Eco") in entry for entry in self.log))
        self.letter("E")
        self.apply_preview()
        np.testing.assert_allclose(self.player.data, np.asarray(self.original) * 1.5, rtol=1e-6)

    def test_whole_audio_canceled_keeps_everything(self):
        self.ask_whole()
        data = self.player.data
        self.press(wx.WXK_ESCAPE)
        self.assertIn("fala: Operação cancelada.", self.log)
        self.assertIs(self.player.data, data)
        self.assertIs(self.manager.current, self.menu_screen)

    def test_partial_substitution_is_refused(self):
        self.select(1, 3)
        self.letter("E")
        self.apply_preview()
        self.select(2, 4)
        self.letter("S")
        error = effects_menu.partial_error("Eco", "Super eco")
        self.assertIn(f"erro [aplicar efeito]: {error.reason} {error.hint}", self.log)

    def test_tail_is_not_part_of_the_region(self):
        self.manager.settings.echo_delay, self.manager.settings.echo_percent = 300, 50
        self.open_menu(effects_menu.build_effects_menu(self.manager, self.player, EFFECTS))
        self.select(1, 2)
        self.letter("E")
        self.apply_preview()
        self.assertEqual(spans(self.player.effect_regions), [(self.tenth, 2 * self.tenth)])
        self.select(2, 3)
        self.letter("E")
        self.assertIsInstance(self.manager.current, PreviewScreen)

    def test_tail_belongs_to_an_effect_on_the_whole_audio(self):
        self.manager.settings.echo_delay, self.manager.settings.echo_percent = 300, 50
        self.open_menu(effects_menu.build_effects_menu(self.manager, self.player, EFFECTS))
        self.letter("E")
        self.apply_preview()
        self.assertGreater(len(self.player.data), len(self.original))
        self.assertEqual(spans(self.player.effect_regions), [(0, len(self.player.data))])
        self.letter("E")
        self.assertIn(f"fala: {effects_menu.already_applied_message('Eco')}", self.log)


if __name__ == "__main__":
    unittest.main()
