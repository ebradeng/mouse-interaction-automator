"""Tests for sampling and active-running-time behaviour."""

import unittest

from automation_core import ActiveTimer, AllowedPositions, choose_scroll_steps


class SequentialRandom:
    def __init__(self):
        self.counter = 0

    def randrange(self, limit):
        result = self.counter % limit
        self.counter += 1
        return result


class RegionSamplingTests(unittest.TestCase):
    def test_overlap_has_no_duplicate_weight(self):
        regions = [(1, 1, 3, 3), (2, 1, 4, 3)]
        points = AllowedPositions(regions, [], (20, 20))
        self.assertEqual(points.total_points, 12)
        chosen = {points.sample(SequentialIndex(i)) for i in range(points.total_points)}
        self.assertEqual(chosen, {(x, y) for x in range(1, 5) for y in range(1, 4)})

    def test_exclusions_override_click_regions(self):
        regions = [(1, 1, 5, 5)]
        blocked = [(2, 2, 4, 4), (4, 3, 6, 6)]
        points = AllowedPositions(regions, blocked, (10, 10))
        expected = {(x, y) for x in range(1, 6) for y in range(1, 6)
                    if not (2 <= x <= 4 and 2 <= y <= 4)
                    and not (4 <= x <= 6 and 3 <= y <= 6)}
        chosen = {points.sample(SequentialIndex(i)) for i in range(points.total_points)}
        self.assertEqual(chosen, expected)
        self.assertEqual(points.total_points, len(expected))

    def test_partial_exclusions_never_consume_clicks(self):
        regions = [(1, 1, 15, 15), (10, 10, 22, 22)]
        blocked = [(1, 1, 14, 22), (18, 18, 22, 22)]
        allowed = AllowedPositions(regions, blocked, (30, 30))
        self.assertGreater(allowed.total_points, 0)
        for _ in range(1000):
            x, y = allowed.sample()
            self.assertTrue(any(l <= x <= r and t <= y <= b for l, t, r, b in regions))
            self.assertFalse(any(l <= x <= r and t <= y <= b for l, t, r, b in blocked))

    def test_scroll_can_include_exclusion(self):
        areas = [(2, 2, 6, 6)]
        blocked = [(3, 3, 5, 5)]
        scroll = AllowedPositions(areas, [], (10, 10))
        click = AllowedPositions(areas, blocked, (10, 10))
        self.assertGreater(scroll.total_points, click.total_points)

    def test_full_exclusion_prevents_start(self):
        with self.assertRaisesRegex(ValueError, "every click position"):
            AllowedPositions([(1, 1, 5, 5)], [(1, 1, 5, 5)], (10, 10))

    def test_failsafe_screen_edges_not_sampled(self):
        points = AllowedPositions([(0, 0, 9, 9)], [], (10, 10))
        self.assertEqual(points.total_points, 64)
        for i in range(points.total_points):
            x, y = points.sample(SequentialIndex(i))
            self.assertTrue(1 <= x <= 8 and 1 <= y <= 8)


class ScrollSelectionTests(unittest.TestCase):
    def test_zero_range_disables_scroll(self):
        for _ in range(100):
            self.assertEqual(choose_scroll_steps((0, 0)), 0)

    def test_mixed_zero_range_can_skip_or_scroll(self):
        class FixedRandom:
            def __init__(self, n, direction):
                self.n, self.direction = n, direction
            def randint(self, low, high):
                self.assert_range = (low, high)
                return self.n
            def choice(self, options):
                return self.direction

        self.assertEqual(choose_scroll_steps((0, 5), FixedRandom(0, -1)), 0)
        self.assertEqual(choose_scroll_steps((0, 5), FixedRandom(3, -1)), -3)
        self.assertEqual(choose_scroll_steps((0, 5), FixedRandom(4, 1)), 4)


class SequentialIndex:
    def __init__(self, index):
        self.index = index

    def randrange(self, limit):
        assert self.index < limit
        return self.index


class ActiveTimerTests(unittest.TestCase):
    def test_pausing_freezes_timer(self):
        ticks = [0.0]
        timer = ActiveTimer(clock=lambda: ticks[0])
        timer.begin(100)
        ticks[0] = 20
        self.assertEqual(timer.remaining(), 80)
        timer.pause()
        ticks[0] = 55
        self.assertEqual(timer.remaining(), 80)
        timer.resume()
        ticks[0] = 95
        self.assertEqual(timer.remaining(), 40)
        ticks[0] = 140
        self.assertEqual(timer.remaining(), 0)

    def test_restarting_resets_countdown(self):
        ticks = [1.0]
        timer = ActiveTimer(clock=lambda: ticks[0])
        timer.begin(60)
        ticks[0] = 40
        self.assertEqual(timer.remaining(), 21)
        timer.begin(120)
        self.assertEqual(timer.remaining(), 120)

    def test_disabled_timer(self):
        timer = ActiveTimer(clock=lambda: 30.0)
        timer.begin(None)
        self.assertIsNone(timer.remaining())
        timer.pause()
        timer.resume()
        self.assertIsNone(timer.remaining())


if __name__ == "__main__":
    unittest.main()
