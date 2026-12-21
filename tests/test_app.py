import unittest

from app import app
from bible_data import _greek_strong_number, _lxx_words, search_expression
from models import Expressao


class BibleAppTests(unittest.TestCase):
    def setUp(self):
        app.testing = True
        self.client = app.test_client()

    def test_book_chapter_and_verse_navigation(self):
        self.assertEqual(self.client.get("/livro/1").status_code, 200)
        chapter = self.client.get("/livro/1/1")
        self.assertIn("No princípio", chapter.get_data(as_text=True))
        verse = self.client.get("/versiculo/1/1/1")
        verse_html = verse.get_data(as_text=True)
        self.assertIn("No princípio", verse_html)
        self.assertIn("H7225", verse_html)
        self.assertNotIn("Morfologia hebraica", verse_html)

    def test_verse_morphology_is_available_as_word_tooltips(self):
        response = self.client.get("/versiculo/1/1/1")
        html = response.get_data(as_text=True)
        self.assertIn('class="word-token" tabindex="0" lang="el" aria-describedby="lxx-word-1"', html)
        self.assertIn('id="lxx-word-1" role="tooltip"', html)
        self.assertIn("<strong>Lema</strong>", html)
        self.assertIn("<strong>Código morfológico</strong>", html)
        self.assertIn("<strong>Strong</strong>", html)
        self.assertIn("<strong>Descrição / transliteração</strong>", html)
        self.assertNotIn("Morfologia hebraica", html)
        self.assertNotIn("Morfologia grega · LXX", html)

    def test_reference_search_and_missing_reference(self):
        result = self.client.get("/buscar", query_string={"q": "João 3:16"})
        self.assertIn("Porque Deus amou", result.get_data(as_text=True))
        missing = self.client.get("/buscar", query_string={"q": "João 3:999"})
        self.assertIn("Referência não encontrada", missing.get_data(as_text=True))

    def test_expression_requires_two_words_and_matches_without_vowels(self):
        with self.assertRaises(ValueError):
            Expressao(("בראשית",))
        results = search_expression("בְּרֵאשִׁית בָּרָא")
        self.assertEqual(
            (results[0]["verse"].livro.nome, results[0]["verse"].capitulo, results[0]["verse"].numero),
            ("Gênesis", 1, 1),
        )

    def test_lxx_lemma_resolves_greek_strong_number_and_description(self):
        response = self.client.get("/versiculo/1/1/1")
        html = response.get_data(as_text=True)
        self.assertIn("G1722", html)
        self.assertIn("G746", html)
        self.assertIn("primary preposition denoting", html)
        self.assertIn("ἐν", html)
        self.assertEqual(_greek_strong_number("ἀρχή"), "G746")
        self.assertIsNone(_greek_strong_number("ἄπειμι"))

    def test_sbl_word_form_incrementally_fills_missing_lxx_lemma(self):
        words = _lxx_words("I Kings", 1, 2)
        fallback = next(word for word in words if word["form"] == "εἶπον")
        self.assertIsNone(_greek_strong_number(fallback["lemma"]))
        self.assertEqual(fallback["morphology"].strong, "G3004")
        self.assertEqual(fallback["morphology"].lema, "λέγω")
        self.assertIn("primary verb", fallback["morphology"].descricao)

    def test_gnt_words_morphology_and_strong_numbers_are_rendered(self):
        response = self.client.get("/versiculo/43/3/16")
        html = response.get_data(as_text=True)
        self.assertIn("ἠγάπησεν", html)
        self.assertIn("V- 3AAI-S--", html)
        self.assertIn("G25", html)
        self.assertIn('id="gnt-word-1" role="tooltip"', html)
        self.assertNotIn("Morfologia grega · GNT", html)


if __name__ == "__main__":
    unittest.main()
