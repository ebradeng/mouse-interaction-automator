"""Integration-style checks for click cycles without opening a desktop window."""

import queue
import sys
import types
import unittest
from unittest.mock import patch

from automation_core import AllowedPositions


class MouseRecorder(types.ModuleType):
    class FailSafeException(Exception):
        pass

    def __init__(self):
        super().__init__('pyautogui')
        self.calls = []
        self.current = (0, 0)

    def size(self):
        return (100, 100)

    def moveTo(self, x, y, duration=0):
        self.current = (x, y)
        self.calls.append(('move', x, y))

    def scroll(self, amount):
        self.calls.append(('scroll', amount))

    def click(self, button):
        self.calls.append(('click', button, self.current))


def load_app(mouse):
    pynput = types.ModuleType('pynput')
    pynput.keyboard = types.SimpleNamespace(GlobalHotKeys=lambda _: None)
    tray = types.ModuleType('pystray')
    tray.Menu = lambda *args: args
    tray.MenuItem = lambda *args, **kwargs: args
    tray.Icon = lambda *args: None
    with patch.dict(sys.modules, {'pyautogui': mouse, 'pynput': pynput, 'pystray': tray}):
        import importlib
        sys.modules.pop('mouse_interaction_automator', None)
        return importlib.import_module('mouse_interaction_automator').MouseAutomationApp


class FakeVar:
    def __init__(self, value):
        self.value = value
    def get(self):
        return self.value


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.mouse = MouseRecorder()
        self.App = load_app(self.mouse)
        self.allowed = AllowedPositions([(5, 5, 40, 40)], [(5, 5, 30, 40)], (100, 100))
        self.scroll_positions = AllowedPositions([(5, 5, 40, 40)], [], (100, 100))
        self.app = object.__new__(self.App)
        self.app.screen_size = (100, 100)
        self.app.messages = queue.Queue()
        self.app.check_ready = lambda: True

    def test_zero_scroll_still_clicks_each_cycle(self):
        waits = [0]
        def wait(_seconds):
            waits[0] += 1
            return waits[0] < 3
        self.app.interruptible_wait = wait
        self.app.automation_loop((self.allowed, self.scroll_positions, (0, 0), (0.1, 0.1), (10, 10), None))
        clicks = [call for call in self.mouse.calls if call[0] == 'click']
        self.assertEqual(len(clicks), 3)
        self.assertFalse(any(call[0] == 'scroll' for call in self.mouse.calls))
        self.assertEqual(waits[0], 3)
        for _, button, (x, y) in clicks:
            self.assertEqual(button, 'left')
            self.assertTrue(31 <= x <= 40 and 5 <= y <= 40)

    def test_enabled_scroll_is_followed_by_one_valid_click(self):
        waits = [0]
        def wait(_seconds):
            waits[0] += 1
            return waits[0] < 2
        self.app.interruptible_wait = wait
        self.app.automation_loop((self.allowed, self.scroll_positions, (1, 4), (0.1, 0.1), (10, 10), None))
        self.assertEqual(sum(call[0] == 'scroll' for call in self.mouse.calls), 1)
        clicks = [call for call in self.mouse.calls if call[0] == 'click']
        self.assertEqual(len(clicks), 1)
        self.assertTrue(31 <= clicks[0][2][0] <= 40)

    def test_start_rejected_if_exclusion_covers_every_click_position(self):
        self.app.check_screen_size = lambda: True
        self.app.click_regions = [(5, 5, 40, 40)]
        self.app.exclusion_zones = [(5, 5, 40, 40)]
        self.app.scroll_min_var = FakeVar('0')
        self.app.scroll_max_var = FakeVar('0')
        self.app.scroll_wait_min_var = FakeVar('0.8')
        self.app.scroll_wait_max_var = FakeVar('1.8')
        self.app.click_wait_min_var = FakeVar('10')
        self.app.click_wait_max_var = FakeVar('180')
        self.app.timer_enabled_var = FakeVar(False)
        with self.assertRaisesRegex(ValueError, 'every click position'):
            self.app.configuration()

    def test_zero_scroll_bounds_accepted_in_configuration(self):
        self.app.check_screen_size = lambda: True
        self.app.click_regions = [(5, 5, 40, 40)]
        self.app.exclusion_zones = [(10, 10, 30, 30)]
        self.app.scroll_min_var = FakeVar('0')
        self.app.scroll_max_var = FakeVar('0')
        self.app.scroll_wait_min_var = FakeVar('0.8')
        self.app.scroll_wait_max_var = FakeVar('1.8')
        self.app.click_wait_min_var = FakeVar('10')
        self.app.click_wait_max_var = FakeVar('180')
        self.app.timer_enabled_var = FakeVar(False)
        result = self.app.configuration()
        self.assertEqual(result[2], (0, 0))
        self.assertGreater(result[0].total_points, 0)


    def test_zero_wait_after_scroll_accepted(self):
        self.app.check_screen_size = lambda: True
        self.app.click_regions = [(5, 5, 40, 40)]
        self.app.exclusion_zones = [(10, 10, 30, 30)]
        self.app.scroll_min_var = FakeVar('1')
        self.app.scroll_max_var = FakeVar('3')
        self.app.click_wait_min_var = FakeVar('10')
        self.app.click_wait_max_var = FakeVar('180')
        self.app.timer_enabled_var = FakeVar(False)
        for minimum, maximum in (('0', '0'), ('0', '1.8'), ('0.5', '0.5')):
            with self.subTest(minimum=minimum, maximum=maximum):
                self.app.scroll_wait_min_var = FakeVar(minimum)
                self.app.scroll_wait_max_var = FakeVar(maximum)
                result = self.app.configuration()
                self.assertEqual(result[3], (float(minimum), float(maximum)))

    def test_negative_wait_after_scroll_is_rejected(self):
        self.app.check_screen_size = lambda: True
        self.app.click_regions = [(5, 5, 40, 40)]
        self.app.exclusion_zones = []
        self.app.scroll_min_var = FakeVar('1')
        self.app.scroll_max_var = FakeVar('3')
        self.app.click_wait_min_var = FakeVar('10')
        self.app.click_wait_max_var = FakeVar('180')
        self.app.timer_enabled_var = FakeVar(False)
        for minimum, maximum in (('-0.1', '1'), ('0', '-0.1'), ('1', '0')):
            with self.subTest(minimum=minimum, maximum=maximum):
                self.app.scroll_wait_min_var = FakeVar(minimum)
                self.app.scroll_wait_max_var = FakeVar(maximum)
                with self.assertRaisesRegex(ValueError, 'Wait after scroll'):
                    self.app.configuration()

    def test_zero_scroll_wait_still_clicks_after_scrolling(self):
        waits = []
        def wait(seconds):
            waits.append(seconds)
            return len(waits) < 2
        self.app.interruptible_wait = wait
        self.app.automation_loop((self.allowed, self.scroll_positions, (1, 3), (0.0, 0.0), (10, 10), None))
        events = [item[0] for item in self.mouse.calls if item[0] in ('scroll', 'click')]
        self.assertEqual(events, ['scroll', 'click'])
        self.assertEqual(waits, [0.0, 10.0])


if __name__ == '__main__':
    unittest.main()
