import csv
import sqlite3
import unittest
from unittest.mock import patch

import bible_data
from app import app


class BibleRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.testing = True
        cls.client = app.test_client()

    def test_ara_connections_are_strictly_read_only(self):
        with bible_data.connect("ARA.sqlite") as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("CREATE TABLE should_not_exist (id INTEGER)")

    def test_huge_integers_in_routes_and_reference_search_do_not_return_500(self):
        huge = "9" * 5000
        huge_64bit = "9" * 25
        for path in (
            f"/versiculo/1/1/{huge_64bit}",
            f"/versiculo/1/{huge_64bit}/1",
            f"/livro/1/{huge_64bit}",
        ):
            self.assertEqual(self.client.get(path).status_code, 404, path)

        self.assertIsNone(bible_data.search_reference(f"João {huge}:1"))
        self.assertIsNone(bible_data.search_reference(f"João 3:{huge}"))
        response = self.client.get("/buscar", query_string={"q": f"João {huge}:1"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Referência não encontrada", response.get_data(as_text=True))

        self.assertIsNone(bible_data.verse_detail(bible_data.get_book(1), 1, 10**30))

    def test_concordance_api_rejects_huge_invalid_and_zero_codes_cleanly(self):
        huge = "9" * 5000
        for corpus in ("hebrew", "nt-strong", "lxx", "gnt"):
            self.assertEqual(
                self.client.get(f"/api/concordancia/{corpus}/G{huge}").status_code, 404
            )
            self.assertEqual(
                self.client.get(f"/api/concordancia/{corpus}/H{huge}").status_code, 404
            )
        for invalid in ("G0", "H0", "G", "H", "X25"):
            self.assertEqual(
                self.client.get(f"/api/concordancia/lxx/{invalid}").status_code, 404
            )
            self.assertEqual(
                self.client.get(f"/api/concordancia/hebrew/{invalid}").status_code, 404
            )

        gnt = self.client.get("/api/concordancia/nt-strong/G0025")
        self.assertEqual(gnt.status_code, 200)
        self.assertEqual(gnt.get_json()["strong"], "G25")

        hebrew = self.client.get("/api/concordancia/hebrew/H00853")
        self.assertEqual(hebrew.status_code, 200)
        self.assertEqual(hebrew.get_json()["strong"], "H853")

    def test_portuguese_text_search_is_literal_unicode_and_returns_full_books(self):
        self.assertEqual(bible_data.search_ara("___"), [])
        self.assertEqual(bible_data.search_ara("%"), [])
        self.assertEqual(bible_data.search_ara(""), [])

        lower = bible_data.search_ara("amável", limit=30)
        upper = bible_data.search_ara("AMÁVEL", limit=30)
        self.assertEqual(len(lower), 4)
        self.assertEqual(
            [(item["chapter"], item["number"]) for item in lower],
            [(item["chapter"], item["number"]) for item in upper],
        )

        heart_lower = bible_data.search_ara("coração", limit=30)
        heart_upper = bible_data.search_ara("CORAÇÃO", limit=30)
        heart_all = bible_data.search_ara("coração")
        self.assertEqual(len(heart_lower), 30)
        self.assertGreater(len(heart_all), 30)
        self.assertEqual(
            [(item["book"].id, item["chapter"], item["number"]) for item in heart_lower],
            [(item["book"].id, item["chapter"], item["number"]) for item in heart_upper],
        )
        self.assertEqual(
            [(item["book"].id, item["chapter"], item["number"]) for item in heart_all[:30]],
            [(item["book"].id, item["chapter"], item["number"]) for item in heart_lower],
        )

        results = bible_data.search_ara("No princípio")
        self.assertTrue(results)
        book = results[0]["book"]
        self.assertEqual(book.id, 1)
        self.assertEqual(book.testamento, "Antigo Testamento")

    def test_word_search_modes_support_all_any_and_partial_word_matches(self):
        book = bible_data.get_book(1)
        verses = {
            (1, 1, 1): "No princípio.",
            (1, 1, 2): "Nosso principiar.",
            (1, 1, 3): "No caminho.",
            (1, 1, 4): "Princípio.",
        }
        folded = {
            key: bible_data._fold_text(text)
            for key, text in verses.items()
        }
        word_tokens = {
            (1, 1, 1): ("no", "principio"),
            (1, 1, 2): ("nosso", "principiar"),
            (1, 1, 3): ("no", "caminho"),
            (1, 1, 4): ("principio",),
        }

        with (
            patch.object(bible_data, "_ara_verses", return_value=verses),
            patch.object(bible_data, "_ara_folded_verses", return_value=folded),
            patch.object(bible_data, "_ara_word_tokens", return_value=word_tokens),
            patch.object(bible_data, "_books_by_id", return_value={1: book}),
        ):
            all_exact = bible_data.search_ara("NO princípio", mode="all")
            all_partial = bible_data.search_ara(
                "no prin", mode="all", partial=True
            )
            any_exact = bible_data.search_ara("no princípio", mode="any")
            any_partial = bible_data.search_ara(
                "no prin", mode="any", partial=True
            )

        self.assertEqual([result["number"] for result in all_exact], [1])
        self.assertEqual([result["number"] for result in all_partial], [1, 2])
        self.assertEqual([result["number"] for result in any_exact], [1, 3, 4])
        self.assertEqual([result["number"] for result in any_partial], [1, 2, 3, 4])

    def test_greek_text_and_multi_strong_searches_span_both_corpora(self):
        indexes = {
            "lxx": {
                "verses": {
                    ("Genesis", 1, 1): {
                        "segments": [("λόγος", "G3056"), (" ", None), ("ἀγάπη", "G26")],
                        "counts": {"G3056": 1, "G26": 1, "G25": 1},
                    },
                    ("Genesis", 1, 2): {
                        "segments": [("ἀγάπη", "G26")],
                        "counts": {"G25": 1},
                    },
                },
                "book_ids": {"Genesis": 1},
                "book_labels": {"Genesis": "Gênesis"},
            },
            "gnt": {
                "verses": {
                    ("Matthew", 1, 1): {
                        "segments": [("λόγος", "G3056")],
                        "counts": {"G3056": 1},
                    },
                },
                "book_ids": {"Matthew": 40},
                "book_labels": {"Matthew": "Mateus"},
            },
        }

        with patch.object(
            bible_data,
            "_greek_concordance_index",
            side_effect=lambda corpus: indexes[corpus],
        ):
            all_words = bible_data.search_greek_text(
                "λόγος ἀγάπη", mode="all"
            )
            partial_words = bible_data.search_greek_text(
                "λογ ἀγ", mode="all", partial=True
            )
            same_verse, codes = bible_data.search_greek_strong_codes(
                "G0025, G3056", relation="same_verse"
            )
            any_verse, _ = bible_data.search_greek_strong_codes(
                "G25 G3056", relation="any_verse"
            )

        self.assertEqual(
            [(result["corpus"], result["chapter"], result["verse"]) for result in all_words],
            [("lxx", 1, 1)],
        )
        self.assertEqual(
            [(result["corpus"], result["verse"]) for result in partial_words],
            [("lxx", 1)],
        )
        self.assertEqual(codes, ("G25", "G3056"))
        self.assertEqual(
            [(result["corpus"], result["verse"]) for result in same_verse],
            [("lxx", 1)],
        )
        self.assertEqual(
            [(result["corpus"], result["verse"]) for result in any_verse],
            [("lxx", 1), ("lxx", 2), ("gnt", 1)],
        )

    def test_verse_and_chapter_navigation_neighbors_are_exact(self):
        first = bible_data.verse_detail(bible_data.get_book(1), 1, 1)
        self.assertIsNone(first["previous_verse"])
        self.assertEqual(
            first["next_verse"], {"book_id": 1, "chapter": 1, "verse": 2}
        )

        book_1_last = bible_data.verse_detail(bible_data.get_book(1), 50, 26)
        self.assertEqual(
            book_1_last["previous_verse"], {"book_id": 1, "chapter": 50, "verse": 25}
        )
        self.assertEqual(
            book_1_last["next_verse"], {"book_id": 2, "chapter": 1, "verse": 1}
        )

        last = bible_data.verse_detail(bible_data.get_book(66), 22, 21)
        self.assertEqual(
            last["previous_verse"], {"book_id": 66, "chapter": 22, "verse": 20}
        )
        self.assertIsNone(last["next_verse"])

        genesis_verses = bible_data.chapter_verses(bible_data.get_book(1), 1)
        self.assertEqual(len(genesis_verses), 31)
        self.assertEqual([v.numero for v in genesis_verses], list(range(1, 32)))
        self.assertEqual(bible_data.chapter_verses(bible_data.get_book(1), 999), [])

        html = self.client.get("/livro/1/1").get_data(as_text=True)
        self.assertIn("/livro/1/2", html)

    def test_concordance_port_text_uses_full_ara_verse_not_truncated_tsv(self):
        groups = bible_data._ara_alignment_index()[(1, 2, 18)]
        strong = groups[0]["strong"]
        data = bible_data.hebrew_strong_concordance(strong)
        genesis = next(book for book in data["books"] if book["book_id"] == 1)
        chapter = next(item for item in genesis["chapters"] if item["chapter"] == 2)
        verse = next(item for item in chapter["verses"] if item["verse"] == 18)
        self.assertEqual(
            verse["port_text"],
            "Disse mais o SENHOR Deus: Não é bom que o homem esteja só; "
            "far-lhe-ei uma auxiliadora que lhe seja idônea.",
        )

        gnt_groups = bible_data._gnt_alignment_index()[(43, 3, 16)]
        gnt_strong = bible_data._normalize_greek_strong_number(gnt_groups[0]["strong"])
        nt_data = bible_data.gnt_strong_concordance(gnt_strong)
        john = next(book for book in nt_data["books"] if book["book_id"] == 43)
        john_3 = next(item for item in john["chapters"] if item["chapter"] == 3)
        john_3_16 = next(item for item in john_3["verses"] if item["verse"] == 16)
        self.assertEqual(
            john_3_16["port_text"],
            bible_data._ara_verses()[(43, 3, 16)],
        )

    def test_old_testament_alignment_has_paired_atomic_greek_columns(self):
        filled = 0
        genesis_1_1 = {}
        with bible_data.ARA_ALIGNMENT_PATH.open(
            encoding="utf-8-sig", newline=""
        ) as source:
            reader = csv.DictReader(source, delimiter="\t")
            for row in reader:
                has_greek = bool(row["grego"])
                self.assertEqual(has_greek, bool(row["strong_grg"]))
                book = int(row["livro"])
                if book > 39:
                    continue
                if not row["forma_hbr"]:
                    self.assertFalse(has_greek)
                    continue
                if not has_greek:
                    continue
                filled += 1
                self.assertNotIn(" ", row["grego"])
                self.assertRegex(row["strong_grg"], r"^G\d+$")
                if (row["livro"], row["capitulo"], row["verso"]) == (
                    "1",
                    "1",
                    "1",
                ) and row["ind_expr"] in {"1", "3", "5", "6", "9"}:
                    genesis_1_1[row["ind_expr"]] = (
                        row["grego"],
                        row["strong_grg"],
                    )
        self.assertGreater(filled, 180_000)
        self.assertEqual(genesis_1_1["1"], ("ἀρχή", "G746"))
        self.assertEqual(genesis_1_1["3"], ("κτίζω", "G2936"))
        self.assertEqual(genesis_1_1["5"], ("θεός", "G2316"))

    def test_oshb_fallback_verse_strongs_are_present_in_hebrew_concordance(self):
        detail = bible_data.verse_detail(bible_data.get_book(23), 38, 2)
        self.assertEqual(detail["alignment"], [])
        hebrew_strongs = {
            word["morphology"].strong for word in detail["hebrew"]
        }
        self.assertIn("H6440", hebrew_strongs)

        data = bible_data.hebrew_strong_concordance("H6440")
        isaiah = next(book for book in data["books"] if book["book_id"] == 23)
        chapter = next(item for item in isaiah["chapters"] if item["chapter"] == 38)
        verse = next(item for item in chapter["verses"] if item["verse"] == 2)
        self.assertGreaterEqual(verse["occurrences"], 1)
        self.assertEqual(verse["port_text"], detail["verse"].texto)

        # Versículo agora coberto pela TSV atualizada também mantém texto ARA na concordância.
        aligned = bible_data.verse_detail(bible_data.get_book(4), 16, 1)
        self.assertTrue(aligned["alignment"])
        aligned_strong = aligned["alignment"][0]["hebrew"]["morphology"].strong
        aligned_data = bible_data.hebrew_strong_concordance(aligned_strong)
        numbers = next(book for book in aligned_data["books"] if book["book_id"] == 4)
        chapter_16 = next(
            item for item in numbers["chapters"] if item["chapter"] == 16
        )
        self.assertTrue(
            any(item["verse"] == 1 for item in chapter_16["verses"])
        )

    def test_lxx_uses_single_edition_for_judges_and_joshua(self):
        with bible_data.connect("lxx.db") as db:
            judg_rows = db.execute(
                "SELECT word FROM content "
                "WHERE book_name = 'JudgB' AND chapter_nr = 1 AND verse_nr = 1 "
                "ORDER BY word_nr"
            ).fetchall()
            josh_rows = db.execute(
                "SELECT word FROM content "
                "WHERE book_name = 'JoshB' AND chapter_nr = 1 AND verse_nr = 1 "
                "ORDER BY word_nr"
            ).fetchall()

        judg_words = bible_data._lxx_words("Judges", 1, 1)
        self.assertEqual([w["form"] for w in judg_words], [r[0] for r in judg_rows])
        self.assertLess(len(judg_words), 40)

        josh_words = bible_data._lxx_words("Joshua", 1, 1)
        self.assertEqual([w["form"] for w in josh_words], [r[0] for r in josh_rows])

    def test_lxx_nehemiah_maps_second_half_of_2esdr_to_canonical_book(self):
        neh_words = bible_data._lxx_words("Nehemiah", 1, 1)
        self.assertTrue(neh_words)
        self.assertEqual(neh_words[0]["form"], "λόγοι")
        self.assertIn("Νεεμια", [w["form"] for w in neh_words])

        with bible_data.connect("lxx.db") as db:
            expected_forms = [
                row[0]
                for row in db.execute(
                    "SELECT word FROM content WHERE book_name = '2Esdr' "
                    "AND chapter_nr = 23 AND verse_nr = 1 ORDER BY word_nr"
                )
            ]
        neh_13_1 = bible_data._lxx_words("Nehemiah", 13, 1)
        self.assertEqual([w["form"] for w in neh_13_1], expected_forms)
        self.assertTrue(expected_forms)

        ezra_1_1 = bible_data._lxx_words("Ezra", 1, 1)
        self.assertTrue(ezra_1_1)
        self.assertNotEqual(ezra_1_1[0]["form"], "λόγοι")

        strong = neh_words[1]["morphology"].strong or next(
            w["morphology"].strong for w in neh_words if w["morphology"].strong
        )
        concordance = bible_data.greek_concordance("lxx", strong)
        nehemiah = next(book for book in concordance["books"] if book["book"] == "Neemias")
        self.assertEqual(nehemiah["book_id"], 16)
        chapter_1 = next(c for c in nehemiah["chapters"] if c["chapter"] == 1)
        verse_1 = next(v for v in chapter_1["verses"] if v["verse"] == 1)
        self.assertEqual(verse_1["study_verse"], 1)
        self.assertTrue(verse_1["ara_text"].startswith("As palavras de Neemias"))

    def test_lxx_concordance_for_judges_does_not_double_count_merged_editions(self):
        judg_1_1 = bible_data._lxx_words("Judges", 1, 1)
        strong = next(w["morphology"].strong for w in judg_1_1 if w["morphology"].strong)
        concordance = bible_data.greek_concordance("lxx", strong)
        judges = next(book for book in concordance["books"] if book["book"] == "Juízes")
        chapter_1 = next(c for c in judges["chapters"] if c["chapter"] == 1)
        verse_1 = next(v for v in chapter_1["verses"] if v["verse"] == 1)
        expected_count = sum(
            1 for w in judg_1_1 if w["morphology"].strong == strong
        )
        self.assertEqual(verse_1["occurrences"], expected_count)
        highlighted = sum(segment["highlight"] for segment in verse_1["segments"])
        self.assertEqual(highlighted, expected_count)


if __name__ == "__main__":
    unittest.main()
