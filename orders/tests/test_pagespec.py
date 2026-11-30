from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from orders.pagespec import build_instructions, parse_ranges


class ParseRangesTests(SimpleTestCase):
    def test_blank_means_all_pages(self):
        self.assertEqual(parse_ranges("", 12), [(1, 12)])

    def test_mixed_ranges_sorted_and_merged(self):
        self.assertEqual(parse_ranges("8-10, 1-3,4, 6", 10), [(1, 4), (6, 6), (8, 10)])

    def test_en_dash_supported(self):
        self.assertEqual(parse_ranges("2–5", 5), [(2, 5)])

    def test_overlap_rejected(self):
        with self.assertRaisesMessage(ValidationError, "more than once"):
            parse_ranges("1-5, 3-8", 10)

    def test_beyond_page_count_rejected(self):
        with self.assertRaisesMessage(ValidationError, "only has 5 pages"):
            parse_ranges("4-6", 5)

    def test_backwards_and_zero_and_garbage(self):
        for bad in ["5-2", "0", "abc", "1-2-3"]:
            with self.assertRaises(ValidationError, msg=bad):
                parse_ranges(bad, 10)


class InstructionTests(SimpleTestCase):
    def test_spec_example_page_one_colour_rest_bw(self):
        self.assertEqual(build_instructions(45, "", "custom", "1"), [(1, 1, True), (2, 45, False)])

    def test_all_colour_respects_page_range(self):
        self.assertEqual(build_instructions(10, "2-3, 7", "colour", ""), [(2, 3, True), (7, 7, True)])

    def test_custom_colour_inside_selection(self):
        self.assertEqual(
            build_instructions(10, "1-6", "custom", "2, 4-5"),
            [(1, 1, False), (2, 2, True), (3, 3, False), (4, 5, True), (6, 6, False)],
        )

    def test_colour_page_outside_selection_rejected(self):
        with self.assertRaisesMessage(ValidationError, "page 9 is not in the pages"):
            build_instructions(10, "1-5", "custom", "9")

    def test_custom_requires_colour_pages(self):
        with self.assertRaises(ValidationError):
            build_instructions(10, "", "custom", "")

    def test_bw_ignores_colour_pages(self):
        self.assertEqual(build_instructions(3, "", "bw", "1"), [(1, 3, False)])
