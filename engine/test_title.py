from test_support import IsolatedTest

from title import bounded_text
import title_overlay


class TestTitle(IsolatedTest):
    def test_long_caption_keeps_complete_sentences(self):
        caption = "Pierwsze zdanie. Drugie zdanie! " + "dalej " * 40
        self.assertEqual(bounded_text(caption, 220), "Pierwsze zdanie. Drugie zdanie!")

    def test_word_boundary(self):
        self.assertEqual(bounded_text("Nowy świetny klip", 10), "Nowy…")
        self.assertEqual(bounded_text("x" * 57, 56), "x" * 55 + "…")

    def test_exact_limit(self):
        self.assertEqual(bounded_text("x" * 220, 220), "x" * 220)

    def test_manual_line_split(self):
        words = "Warhammer 40k Reaction".split()
        self.assertIsNone(title_overlay.forced(words, {"split": 0}))
        self.assertEqual(
            title_overlay.forced(words, {"split": 1}), ["Warhammer", "40k Reaction"]
        )
        self.assertEqual(title_overlay.forced(words, {"split": 9}), [" ".join(words)])
        for design in title_overlay.DESIGNS:
            heights = [
                title_overlay.render(
                    {"title": " ".join(words), "titleStyle": {"design": design, "split": n}}
                ).height
                for n in (1, 3)
            ]
            self.assertGreater(heights[0], heights[1], design)  # two lines are taller
        with self.assertRaises(ValueError):
            title_overlay.style_for({"titleStyle": {"split": -1}})
