import unittest

from repaper import protocol as P
from repaper import uinput as U
from repaper.tablet import (
    ButtonReader,
    PenTracker,
    make_mapper,
    make_screen_mapper,
    parse_screen,
)

UNIT = 100  # raw units per mm


class PenTrackerTest(unittest.TestCase):
    def setUp(self):
        size = {"zone_width": 21000, "zone_height": 27000, "zone_left": 300, "zone_top": 500}
        d = P.Description(slate_width=21600, slate_height=28000, name="", firmware=b"", **size)
        self.tracker = PenTracker(make_mapper(d, 270), UNIT, hover_mm=40)

    def pen(self, x=10000, y=10000, z=0, contact=False):
        return P.Pen(x, y, 0, 0, contact, z=z, source=0x05)

    def test_follows_the_pen(self):
        self.assertEqual(self.tracker.update(self.pen(300, 500), 0), (0, 21000))
        self.assertEqual(self.tracker.update(self.pen(21300, 500), 0), (0, 0))

    def test_a_pen_beside_the_tablet_is_not_in_use(self):
        self.assertIsNotNone(self.tracker.update(self.pen(21300 + UNIT // 2, 500), 0))
        self.assertIsNone(self.tracker.update(self.pen(21300 + 3 * UNIT, 500), 0))
        writing = self.pen(21300 + 3 * UNIT, 500, contact=True)
        self.assertIsNotNone(self.tracker.update(writing, 0))
        beside = self.pen(21300 + 30 * UNIT, 500 - 20 * UNIT)
        self.assertIsNone(self.tracker.update(beside, 0))

    def test_height_with_any_sign(self):
        for z in (39 * UNIT, -39 * UNIT):
            self.assertIsNotNone(self.tracker.update(self.pen(z=z), 0))
        for z in (41 * UNIT, -41 * UNIT):
            self.assertIsNone(self.tracker.update(self.pen(z=z), 0))
            self.assertIsNotNone(self.tracker.update(self.pen(z=z, contact=True), 0))

    def test_a_still_pen_is_released_until_it_moves(self):
        for i in range(6):  # with the noise of the sensor
            self.assertIsNotNone(self.tracker.update(self.pen(10000 + i % 2 * 50), i / 2))
        self.assertIsNone(self.tracker.update(self.pen(), 3.5))
        self.assertIsNotNone(self.tracker.update(self.pen(10000 + 2 * UNIT), 3.6))

    def test_writing_without_moving_is_not_abandoning(self):
        for second in range(10):
            self.assertIsNotNone(self.tracker.update(self.pen(contact=True), second))

    def test_silence(self):
        self.tracker.update(self.pen(), 10)
        self.assertFalse(self.tracker.is_silent(10.2))
        self.assertTrue(self.tracker.is_silent(10.4))


class ButtonReaderTest(unittest.TestCase):
    def read(self, *codes):
        reader = ButtonReader()
        return [reader.pressed(P.parse_block(P.Block(0x08, bytes([code])))) for code in codes]

    def test_complete_presses(self):
        self.assertEqual(self.read(*range(8)), [None, None, 1, 2, 1, 2, None, None])
        self.assertIsNone(ButtonReader().pressed(P.Status(50, False)))

    def test_a_press_with_every_event_counts_once(self):
        self.assertEqual(self.read(0x0A, 0x0F, 2, 0x0B, 5, 0x10), [1, None, None, 2, None, None])


class ScreenTest(unittest.TestCase):
    def test_uses_a_part_of_the_desktop(self):
        right = make_screen_mapper(parse_screen("0.5,0,0.5,1"), 1000, 800)
        self.assertEqual(right(0, 0), (500, 0))
        self.assertEqual(right(1000, 800), (1000, 800))
        self.assertEqual(right(-50, 900), (500, 800))  # it does not get into the other screen
        whole = make_screen_mapper(parse_screen("0,0,1,1"), 1000, 800)
        self.assertEqual(whole(123, 456), (123, 456))

    def test_rejects_what_does_not_fit(self):
        for text in ("0.5,0,0.6,1", "0,0,0,1", "1,2", "a,b,c,d", "-0.1,0,1,1"):
            with self.assertRaises(ValueError):
                parse_screen(text)


class FakeMouse(U.VirtualMouse):
    """Collects the events instead of creating a device."""

    def __init__(self):
        self.max_x, self.max_y, self.in_range, self.touching = 1000, 800, False, False
        self.events = []

    def _emit(self, *event):
        self.events.append(event)


class VirtualMouseTest(unittest.TestCase):
    def test_arrives_before_pressing_and_releases_when_leaving(self):
        mouse = FakeMouse()
        mouse.update(10, 20, True)
        syn = (U.EV_SYN, U.SYN_REPORT, 0)
        position = [(U.EV_ABS, U.ABS_X, 10), (U.EV_ABS, U.ABS_Y, 20)]
        self.assertEqual(mouse.events, [*position, syn, (U.EV_KEY, U.BTN_LEFT, 1), syn])
        mouse.events.clear()
        mouse.leave()
        self.assertEqual(mouse.events, [(U.EV_KEY, U.BTN_LEFT, 0), syn])
        mouse.events.clear()
        mouse.leave()
        self.assertEqual(mouse.events, [])


if __name__ == "__main__":
    unittest.main()
