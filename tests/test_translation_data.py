import random
import sqlite3
import tempfile
import unittest
from pathlib import Path

from train_hebrew_translation import REPLAY_CAPACITY, _reverse_examples, _update_replay
from translation_data import TrainingExample, VerseCorpus


class VerseCorpusTests(unittest.TestCase):
    def test_training_example_can_be_reversed_for_hebrew_to_portuguese(self):
        example = TrainingExample("ARA", 1, 1, 1, "No princípio.", "בְּרֵאשִׁית")

        reversed_example = _reverse_examples([example])[0]

        self.assertEqual(reversed_example.source, "בְּרֵאשִׁית")
        self.assertEqual(reversed_example.target, "No princípio.")

    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_dir = Path(self.temporary_directory.name)
        for filename in ("ARA.sqlite", "ACF.sqlite", "ARC.sqlite"):
            connection = sqlite3.connect(self.database_dir / filename)
            connection.execute(
                """CREATE TABLE verse (
                    id INTEGER, book_id INTEGER, chapter INTEGER, verse INTEGER, text TEXT
                )"""
            )
            connection.executemany(
                "INSERT INTO verse VALUES (?, ?, ?, ?, ?)",
                (
                    (1, 1, 1, 1, f"{filename[:3]} primeiro"),
                    (2, 1, 1, 2, f"{filename[:3]} segundo"),
                    (3, 40, 1, 1, "漢"),
                ),
            )
            connection.commit()
            connection.close()

        connection = sqlite3.connect(self.database_dir / "OSHB.db")
        connection.execute(
            """CREATE TABLE Words (
                WordID INTEGER, Verse INTEGER, Chapter INTEGER,
                WordIndex INTEGER, Form TEXT, nr_sq_livro INTEGER
            )"""
        )
        connection.executemany(
            "INSERT INTO Words VALUES (?, ?, ?, ?, ?, ?)",
            (
                (1, 1, 1, 1, "ב/ראשית", 1),
                (2, 1, 1, 2, "ברא", 1),
                (3, 1, 1, 1, "אחר", 2),
            ),
        )
        connection.commit()
        connection.close()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_seed_uses_the_same_verse_in_all_translations_and_ordered_hebrew_forms(self):
        with VerseCorpus(self.database_dir) as corpus:
            examples, unmatched = corpus.seed_examples()

        self.assertEqual(unmatched, 0)
        self.assertEqual([item.translation for item in examples], ["ARA", "ACF", "ARC"])
        self.assertEqual([item.target for item in examples], ["ב/ראשית ברא"] * 3)
        self.assertEqual({item.verse for item in examples}, {1})

    def test_chapter_pairs_by_book_chapter_and_verse_and_reports_unmatched_verses(self):
        with VerseCorpus(self.database_dir) as corpus:
            examples, unmatched = corpus.chapter_examples(1, 1)

        self.assertEqual(len(examples), 3)
        self.assertEqual(unmatched, 3)
        self.assertEqual({item.target for item in examples}, {"ב/ראשית ברא"})

    def test_chapter_list_and_vocabulary_cover_the_ot_only(self):
        with VerseCorpus(self.database_dir) as corpus:
            self.assertEqual(corpus.chapters(1), [1])
            vocabulary = corpus.vocabulary()

        self.assertIn("ב", vocabulary)
        self.assertIn("A", vocabulary)
        self.assertNotIn("漢", vocabulary)

    def test_rejects_books_outside_the_hebrew_corpus(self):
        with VerseCorpus(self.database_dir) as corpus:
            with self.assertRaises(ValueError):
                corpus.chapters(40)

    def test_replay_buffer_stays_bounded_as_chapters_are_added(self):
        examples = [
            TrainingExample("ARA", 1, 1, verse, "source", f"target {verse}")
            for verse in range(REPLAY_CAPACITY + 20)
        ]
        memory = []
        seen = _update_replay(memory, examples, 0, random.Random(1729))

        self.assertEqual(len(memory), REPLAY_CAPACITY)
        self.assertEqual(seen, len(examples))
        self.assertTrue(all(example in examples for example in memory))

    def test_chapter_examples_materializes_verse_iterables_once(self):
        with VerseCorpus(self.database_dir) as corpus:
            expected = corpus.chapter_examples(1, 1, verses={1, 2})
            from_generator = corpus.chapter_examples(
                1, 1, verses=(verse for verse in [2, 1, 2])
            )
            single = corpus.chapter_examples(1, 1, verses=iter([1]))
            only_first = corpus.chapter_examples(1, 1, verses=[1])
            self.assertEqual(corpus.chapter_examples(1, 1, verses=[]), ([], 0))
            self.assertEqual(
                corpus.chapter_examples(1, 1, verses=(v for v in [])), ([], 0)
            )

        self.assertEqual(from_generator, expected)
        self.assertEqual(single, only_first)
        self.assertEqual(len(single[0]), 3)
        self.assertTrue(all(example.verse == 1 for example in single[0]))

    def test_database_directory_with_uri_special_characters_is_supported(self):
        with tempfile.TemporaryDirectory() as root:
            special_dir = Path(root) / "pasta #1?x=2%50"
            special_dir.mkdir()
            for filename in ("ARA.sqlite", "ACF.sqlite", "ARC.sqlite", "OSHB.db"):
                (special_dir / filename).write_bytes(
                    (self.database_dir / filename).read_bytes()
                )
            with VerseCorpus(special_dir) as corpus:
                examples, unmatched = corpus.seed_examples()

            self.assertEqual(unmatched, 0)
            self.assertEqual(len(examples), 3)
            self.assertFalse((Path(root) / "pasta").exists())


if __name__ == "__main__":
    unittest.main()
