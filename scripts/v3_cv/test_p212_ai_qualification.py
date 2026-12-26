"""AI-assisted qualification helpers on synthetic geometry only."""

import unittest

from scripts.v3_cv.p212_ai_qualification import edge_shift_iou

QUAD = [(100, 100), (500, 100), (500, 700), (100, 700)]


class GeometryTest(unittest.TestCase):
    def test_no_shift_is_identity(self):
        worst, _ = edge_shift_iou(QUAD, 0, 800, 800)
        self.assertGreater(worst, 0.999)

    def test_shift_cost_grows_with_distance_and_matches_area_ratio(self):
        small, _ = edge_shift_iou(QUAD, 10, 800, 800)
        big, per_edge = edge_shift_iou(QUAD, 40, 800, 800)
        self.assertGreater(small, big)
        self.assertAlmostEqual(big, 400 / 440, delta=0.02)  # a 40 px shift of the 400 px side
        self.assertEqual(len(per_edge), 4)


if __name__ == "__main__":
    unittest.main()
