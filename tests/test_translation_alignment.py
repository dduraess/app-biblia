import sys
import unittest
from unittest.mock import patch

try:
    import numpy as np
    from translation_alignment import (
        align_by_attention,
        group_portuguese_words,
        translate_hebrew_to_portuguese,
    )
    HAS_NUMPY = True
except ModuleNotFoundError:
    HAS_NUMPY = False


@unittest.skipUnless(HAS_NUMPY, "numpy não instalado; instale requirements-ml.txt")
class TranslationAlignmentTests(unittest.TestCase):
    def test_groups_hebrew_words_under_the_attended_portuguese_words(self):
        source = "Hoje casa"
        hebrew_words = [{"form": "ב"}, {"form": "בית"}]
        attention = [[0.0] * (len(source) + 2) for _ in range(5)]
        attention[0][1] = 1.0
        for target_index in range(2, 5):
            attention[target_index][6] = 1.0

        columns = align_by_attention(source, hebrew_words, attention)

        self.assertEqual(
            [(column["portuguese"], [word["form"] for word in column["hebrew"]])
             for column in columns],
            [("Hoje", ["ב"]), ("casa", ["בית"])],
        )

    def test_keeps_multiple_hebrew_words_under_one_portuguese_word_when_attention_agrees(self):
        source = "casa hoje"
        hebrew_words = [{"form": "א"}, {"form": "ב"}]
        attention = [[0.0] * (len(source) + 2) for _ in range(3)]
        attention[0][1] = 1.0
        attention[2][1] = 1.0

        columns = align_by_attention(source, hebrew_words, attention)

        self.assertEqual(
            [word["form"] for word in columns[0]["hebrew"]],
            ["א", "ב"],
        )

    def test_groups_articles_prepositions_and_conjunctions_with_the_next_lexical_word(self):
        groups = group_portuguese_words("No princípio, os céus e a terra.")

        self.assertEqual(
            [group["portuguese"] for group in groups],
            ["No princípio,", "os céus", "e a terra."],
        )

    def test_generates_model_translation_until_eos(self):
        metadata = {
            "vocabulary": ["<pad>", "<bos>", "<eos>", "<unk>", "א", "ב", " "],
            "special_tokens": ["<pad>", "<bos>", "<eos>", "<unk>"],
        }

        class FakeSession:
            def __init__(self):
                self.next_tokens = [4, 6, 5, 2]

            def run(self, _outputs, _inputs):
                token_id = self.next_tokens.pop(0)
                logits = np.zeros((1, 1, len(metadata["vocabulary"])), dtype=np.float32)
                logits[0, 0, token_id] = 1.0
                return [logits]

        with patch("translation_alignment._load_runtime", return_value=(metadata, FakeSession())):
            translation = translate_hebrew_to_portuguese("בְּרֵאשִׁית")

        self.assertEqual(translation, "א ב")

    def test_marks_model_translation_when_generation_reaches_its_limit(self):
        metadata = {
            "vocabulary": ["<pad>", "<bos>", "<eos>", "<unk>", "א"],
            "special_tokens": ["<pad>", "<bos>", "<eos>", "<unk>"],
        }

        class FakeSession:
            def run(self, _outputs, _inputs):
                logits = np.zeros((1, 1, len(metadata["vocabulary"])), dtype=np.float32)
                logits[0, 0, 4] = 1.0
                return [logits]

        with patch("translation_alignment._load_runtime", return_value=(metadata, FakeSession())):
            translation = translate_hebrew_to_portuguese("בְּרֵאשִׁית")

        self.assertEqual(translation, "א" * 64 + "…")

    def test_rejects_truncated_or_non_2d_attention_matrices(self):
        hebrew_words = [{"form": "א"}, {"form": "ב"}]
        with self.assertRaises(ValueError):
            align_by_attention("casa hoje", hebrew_words, [np.ones(11), np.ones(3)])
        with self.assertRaises(ValueError):
            align_by_attention("casa hoje", hebrew_words, np.ones(20))
        with self.assertRaises(ValueError):
            align_by_attention("casa hoje", hebrew_words, np.ones((2, 11)))

    def test_rejects_generated_token_outside_vocabulary(self):
        metadata = {
            "vocabulary": ["<pad>", "<bos>", "<eos>", "<unk>", "א"],
            "special_tokens": ["<pad>", "<bos>", "<eos>", "<unk>"],
        }

        class FakeSession:
            def run(self, _outputs, _inputs):
                logits = np.zeros((1, 1, len(metadata["vocabulary"]) + 5), dtype=np.float32)
                logits[0, 0, len(metadata["vocabulary"]) + 1] = 1.0
                return [logits]

        with patch("translation_alignment._load_runtime", return_value=(metadata, FakeSession())):
            with self.assertRaises(RuntimeError):
                translate_hebrew_to_portuguese("בְּרֵאשִׁית")

    def test_control_characters_do_not_glue_words_together(self):
        groups = group_portuguese_words("descendê\x7fncia para sempre.")

        self.assertEqual(
            [group["portuguese"] for group in groups],
            ["descendê", "ncia", "para sempre."],
        )
        first_start, first_end = groups[0]["span"]
        self.assertEqual("descendê\x7fncia"[first_start:first_end], "descendê")

    def test_missing_onnxruntime_raises_clear_runtime_error(self):
        import translation_alignment

        with patch.dict(sys.modules, {"onnxruntime": None}):
            translation_alignment._load_runtime.cache_clear()
            try:
                with self.assertRaisesRegex(RuntimeError, "requirements-ml.txt"):
                    translation_alignment._load_runtime()
            finally:
                translation_alignment._load_runtime.cache_clear()


if __name__ == "__main__":
    unittest.main()
