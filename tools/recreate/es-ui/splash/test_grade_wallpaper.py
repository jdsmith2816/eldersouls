import copy
import unittest

import numpy as np

import grade_wallpaper as grading


class WallpaperGradeTests(unittest.TestCase):
    def setUp(self):
        self.parameters = {
            "preprocess": {"diameter": 5, "sigma_colour_255": 8, "sigma_space": 1.2},
            "spatial": {"radius_source_pixels": 2.8, "threshold": 0,
                        "blend": 0, "glow": 0, "vignette": 0},
            "rgb_polynomial_coefficients": np.concatenate((np.eye(3), np.zeros((6, 3)))).tolist(),
            "banner_field": {"degree": 1, "black_gate": .12,
                             "coefficients": np.concatenate((np.ones((4, 3)), np.zeros((4, 3)))).tolist()}}

    def test_uniform_field_preserves_colour_and_strong_edges(self):
        image = np.full((32, 32, 3), .15, np.float32)
        image[:, 16:] = .8
        np.testing.assert_allclose(grading.grade(image, self.parameters), image, atol=1e-6)

    def test_atmospheric_offset_does_not_lift_black_lettering(self):
        parameters = copy.deepcopy(self.parameters)
        parameters["banner_field"]["coefficients"][4:] = np.full((4, 3), .1).tolist()
        image = np.zeros((32, 32, 3), np.float32)
        image[:, 16:] = .4
        result = grading.grade(image, parameters)
        np.testing.assert_array_equal(result[:, :16], 0)
        np.testing.assert_allclose(result[:, 16:], .5, atol=1e-6)

    def test_field_stays_inside_its_control_point_bounds(self):
        field = {"degree": 1, "coefficients": [[.2, .4, .6], [.8, 1., 1.2],
                   [.3, .5, .7], [.9, 1.1, 1.3], *([[0, 0, 0]] * 4)]}
        gain, offset = grading.colour_fields((1400, 2050), field)
        self.assertGreaterEqual(float(gain.min()), .2 - 1e-6)
        self.assertLessEqual(float(gain.max()), 1.3 + 1e-6)
        np.testing.assert_array_equal(offset, 0)


if __name__ == "__main__":
    unittest.main()
