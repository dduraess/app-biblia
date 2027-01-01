from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bible_data
from app import app
from bible_data import _gnt_words, _greek_strong_number, _lxx_words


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

    def test_old_testament_verse_uses_tsv_hebrew_groups_and_separate_lxx(self):
        detail = bible_data.verse_detail(bible_data.get_book(1), 1, 1)
        self.assertEqual(detail["alignment"][0]["port"], ("No", "princípio,"))
        self.assertEqual(
            " ".join(word for group in detail["alignment"] for word in group["port"]),
            "No princípio, criou Deus os céus e a terra.",
        )
        self.assertEqual(detail["alignment"][0]["hebrew"]["form"], "רֵאשִׁית")
        self.assertEqual(detail["gnt_alignment"], [])
        self.assertEqual(
            detail["alignment"][0]["hebrew"]["morphology"].strong, "H7225"
        )
        self.assertEqual(len(detail["lxx"]), 10)

        html = self.client.get("/versiculo/1/1/1").get_data(as_text=True)
        alignment_table = html.index('class="alignment-table"')
        greek_card = html.index("SEPTUAGINTA · LXX")
        lxx_card = html.index('class="translation-card lxx-unaligned-card"')
        self.assertLess(alignment_table, greek_card)
        self.assertGreater(lxx_card, alignment_table)
        self.assertNotIn('class="translation-card ara-card"', html)
        self.assertIn('aria-label="Alinhamento ARA e hebraico"', html)
        self.assertNotIn("ALMEIDA REVISTA E ATUALIZADA", html)
        self.assertIn(
            '<span class="alignment-port" lang="pt">No princípio,</span>', html
        )
        self.assertIn(
            '<span class="alignment-port" lang="pt">a terra.</span>', html
        )
        self.assertIn('class="translation-card lxx-unaligned-card"', html)
        self.assertIn('id="lxx-word-1" role="tooltip"', html)
        self.assertIn('data-concordance="gnt" data-strong="G1722"', html)

    def test_old_testament_alignment_puts_lxx_greek_after_portuguese(self):
        detail = bible_data.verse_detail(bible_data.get_book(1), 1, 1)
        first = detail["alignment"][0]
        self.assertEqual(first["greek"]["form"], "ἀρχῇ")
        self.assertEqual(first["greek"]["morphology"].strong, "G746")
        self.assertIsNone(detail["alignment"][1]["greek"])
        self.assertFalse(detail["lxx_fully_aligned"])

        html = self.client.get("/versiculo/1/1/1").get_data(as_text=True)
        first_cell = html[html.index("<tbody>") : html.index("</td>")]
        self.assertLess(
            first_cell.index("alignment-hebrew"),
            first_cell.index("alignment-port"),
        )
        self.assertLess(
            first_cell.index("alignment-port"),
            first_cell.index("alignment-greek"),
        )
        self.assertIn('id="aligned-lxx-word-1" role="tooltip"', html)
        self.assertIn(
            'data-concordance="gnt" data-strong="G746"', html
        )
        self.assertIn("SEPTUAGINTA · LXX", html)

    def test_old_testament_hides_lxx_card_when_whole_verse_is_aligned(self):
        detail = bible_data.verse_detail(bible_data.get_book(13), 1, 2)
        self.assertTrue(detail["lxx_fully_aligned"])
        self.assertTrue(all(group["greek"] for group in detail["alignment"]))

        html = self.client.get("/versiculo/13/1/2").get_data(as_text=True)
        self.assertNotIn("SEPTUAGINTA · LXX", html)
        self.assertNotIn('class="translation-card lxx-unaligned-card"', html)
        self.assertIn('id="aligned-lxx-word-1" role="tooltip"', html)
        self.assertLess(
            html.index("alignment-hebrew"),
            html.index("alignment-port"),
        )
        self.assertLess(
            html.index("alignment-port"),
            html.index("alignment-greek"),
        )

    def test_alignment_groups_do_not_wrap_inside_cells(self):
        css = (
            Path(__file__).resolve().parent.parent / "static" / "style.css"
        ).read_text(encoding="utf-8")
        self.assertIn(".alignment-table tbody{display:flex;flex-wrap:wrap", css)
        self.assertIn(".alignment-table td{display:flex;flex:0 0 auto", css)
        self.assertIn(
            ".alignment-port{font:15px/1.6 var(--serif);white-space:nowrap}",
            css,
        )

    def test_old_testament_without_tsv_alignment_keeps_oshb_fallback(self):
        detail = bible_data.verse_detail(bible_data.get_book(23), 38, 2)
        self.assertEqual(detail["alignment"], [])
        self.assertTrue(detail["hebrew"])
        self.assertIn("indisponível", detail["alignment_note"])
        html = self.client.get("/versiculo/23/38/2").get_data(as_text=True)
        self.assertIn('data-concordance="hebrew"', html)

    def test_hebrew_strong_concordance_returns_tsv_verse_and_aggregate_counts(self):
        response = self.client.get("/api/concordancia/hebrew/H853")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        genesis = next(book for book in data["books"] if book["book"] == "Gênesis")
        chapter = next(item for item in genesis["chapters"] if item["chapter"] == 1)
        verse = next(item for item in chapter["verses"] if item["verse"] == 1)
        self.assertEqual(verse["occurrences"], 2)
        self.assertEqual(
            verse["port_text"], "No princípio, criou Deus os céus e a terra."
        )
        self.assertEqual(
            chapter["occurrences"],
            sum(item["occurrences"] for item in chapter["verses"]),
        )
        self.assertEqual(
            genesis["occurrences"],
            sum(item["occurrences"] for item in genesis["chapters"]),
        )
        self.assertEqual(
            data["total_occurrences"],
            sum(book["occurrences"] for book in data["books"]),
        )
        self.assertEqual(
            data["verse_count"],
            sum(
                len(chapter["verses"])
                for book in data["books"]
                for chapter in book["chapters"]
            ),
        )
        self.assertEqual(
            self.client.get("/api/concordancia/hebrew/G853").status_code, 404
        )

        html = self.client.get("/versiculo/1/1/1").get_data(as_text=True)
        self.assertIn(
            'data-concordance="hebrew" data-strong="H853"', html
        )
        self.assertIn('aria-controls="strong-concordance"', html)

    def test_verse_morphology_is_available_as_word_tooltips(self):
        response = self.client.get("/versiculo/1/1/1")
        html = response.get_data(as_text=True)
        self.assertIn('class="word-token" tabindex="0" lang="el" aria-describedby="lxx-word-1"', html)
        self.assertIn('id="lxx-word-1" role="tooltip"', html)
        self.assertIn("<strong>Lema</strong>", html)
        self.assertIn("<strong>Código morfológico</strong>", html)
        self.assertIn("<strong>Strong</strong>", html)
        self.assertIn("<strong>Transliteração</strong>", html)
        self.assertIn("<strong>Pronúncia</strong>", html)
        self.assertIn("archḗ", html)
        self.assertIn("ar-khay&#39;", html)
        self.assertIn("<strong>Descrição</strong>", html)
        self.assertIn("rêʼshîyth", html)
        self.assertIn("ray-sheeth&#39;", html)
        self.assertNotIn("Morfologia hebraica", html)
        self.assertNotIn("Morfologia grega · LXX", html)

    def test_reference_search_and_missing_reference(self):
        result = self.client.get("/buscar", query_string={"q": "João 3:16"})
        self.assertIn("Porque Deus amou", result.get_data(as_text=True))
        missing = self.client.get("/buscar", query_string={"q": "João 3:999"})
        self.assertIn("Referência não encontrada", missing.get_data(as_text=True))

    def test_search_route_passes_word_mode_and_partial_option(self):
        with patch("app.search_ara", return_value=[]) as search:
            response = self.client.get(
                "/buscar",
                query_string={"q": "no prin", "mode": "all", "partial": "1"},
            )

        self.assertEqual(response.status_code, 200)
        search.assert_called_once_with("no prin", mode="all", partial=True)
        html = response.get_data(as_text=True)
        self.assertIn('option value="all" selected', html)
        self.assertIn('name="partial" value="1"', html)
        self.assertIn("checked", html)

        with patch("app.search_ara", return_value=[]) as search:
            self.client.get(
                "/buscar",
                query_string={"q": "no prin", "mode": "literal", "partial": "1"},
            )
        search.assert_called_once_with("no prin", mode="literal", partial=False)

    def test_search_results_paginate_all_matches_and_keep_search_options(self):
        book = bible_data.get_book(1)
        matches = [
            {
                "book": book,
                "chapter": 1,
                "number": index,
                "text": f"Resultado {index}",
            }
            for index in range(1, 66)
        ]
        with patch("app.search_ara", return_value=matches):
            page_two = self.client.get(
                "/buscar",
                query_string={
                    "q": "consulta",
                    "mode": "any",
                    "partial": "1",
                    "page": "2",
                },
            )
            page_three = self.client.get(
                "/buscar",
                query_string={
                    "q": "consulta",
                    "mode": "any",
                    "partial": "1",
                    "page": "3",
                },
            )

        page_two_html = page_two.get_data(as_text=True)
        self.assertEqual(page_two_html.count('class="result-card"'), 30)
        self.assertIn("65 encontrados", page_two_html)
        self.assertIn("Resultado 31", page_two_html)
        self.assertIn("Resultado 60", page_two_html)
        self.assertNotIn("Resultado 30", page_two_html)
        self.assertIn('aria-current="page">2</span>', page_two_html)
        self.assertIn("partial=1", page_two_html)
        self.assertIn("page=3", page_two_html)

        page_three_html = page_three.get_data(as_text=True)
        self.assertEqual(page_three_html.count('class="result-card"'), 5)
        self.assertIn("Resultado 65", page_three_html)

    def test_home_separates_portuguese_and_greek_searches(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn('id="nav-q"', html)
        self.assertIn('id="hero-q"', html)
        self.assertIn('id="greek-home-q"', html)
        self.assertEqual(html.count('name="q"'), 2)
        self.assertIn("Buscar por códigos Strong", html)
        self.assertIn("Na mesma ocorrência", html)
        self.assertIn("Quaisquer versículos", html)

    def test_greek_search_route_supports_text_and_multi_strong_modes(self):
        greek_result = {
            "book_id": 1,
            "book": "Gênesis",
            "chapter": 1,
            "verse": 1,
            "text": "λόγος",
            "corpus": "lxx",
            "corpus_label": "SEPTUAGINTA · LXX",
        }
        with patch("app.search_greek_text", return_value=[greek_result]) as search_text:
            response = self.client.get(
                "/buscar-grego",
                query_string={"q": "λόγος", "mode": "all", "partial": "1"},
            )
        self.assertEqual(response.status_code, 200)
        search_text.assert_called_once_with("λόγος", mode="all", partial=True)
        self.assertIn(
            'option value="all" selected',
            response.get_data(as_text=True),
        )
        self.assertIn("Gênesis 1:1", response.get_data(as_text=True))
        self.assertIn('lang="el">λόγος', response.get_data(as_text=True))

        with patch(
            "app.search_greek_strong_codes",
            return_value=(
                [{**greek_result, "matched_codes": ("G25", "G3056")}],
                ("G25", "G3056"),
            ),
        ) as search_strong:
            response = self.client.get(
                "/buscar-grego",
                query_string={
                    "q": "G0025 G3056",
                    "strong": "1",
                    "strong_relation": "any_verse",
                },
            )
        self.assertEqual(response.status_code, 200)
        search_strong.assert_called_once_with(
            "G0025 G3056", relation="any_verse"
        )
        html = response.get_data(as_text=True)
        self.assertRegex(
            html, r'name="strong_relation" value="any_verse"\s+checked'
        )
        self.assertIn('name="strong" value="1" checked', html)
        self.assertIn("G25, G3056", html)

    def test_hebrew_expression_search_is_removed_from_navigation_and_routes(self):
        home_html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("Buscar expressão hebraica", home_html)
        self.assertNotIn(">Expressões</a>", home_html)
        self.assertEqual(self.client.get("/expressao").status_code, 404)

    def test_lxx_lemma_resolves_greek_strong_number_and_description(self):
        response = self.client.get("/versiculo/1/1/1")
        html = response.get_data(as_text=True)
        self.assertIn("G1722", html)
        self.assertIn("G746", html)
        self.assertIn("primary preposition denoting", html)
        self.assertIn("ἐν", html)
        self.assertEqual(_greek_strong_number("ἀρχή"), "G746")
        self.assertIsNone(_greek_strong_number("ἄπειμι"))

    def test_lxx_compound_lemma_matches_tokenized_strong_lemma(self):
        words = _lxx_words("I Kings", 1, 1)
        compound = next(word for word in words if word["form"] == "προβεβηκὼς")
        self.assertEqual(compound["morphology"].strong, "G4260")
        self.assertIn("walk forward", compound["morphology"].descricao)
        self.assertEqual(_greek_strong_number("ΒΑΙΝΩ, ΠΡΟ"), "G4260")

    def test_tbesg_lexicon_enriches_lxx_and_gnt_tooltips(self):
        source = (
            "eStrong\tdStrong\tuStrong\tGreek\tTransliteration\tMorph\tGloss\tDefinition\n"
            "G1138\tG1138\tG1138\tΔαυείδ, Δαυίδ\tDauid\tN:N-M-P\tDavid\t"
            "<b>TBESG LXX fixture</b> &amp; plain text\n"
            "G0025\tG0025\tG0025\tἀγαπάω\tagapaō\tG:V\tto love\t"
            "<b>TBESG GNT fixture</b> &amp; plain text\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tbesg.txt"
            path.write_text(source, encoding="utf-8")
            with patch.object(bible_data, "TBESG_LEXICON_PATH", path):
                bible_data._tbesg_index.cache_clear()
                bible_data._lxx_strong_pair_index.cache_clear()
                bible_data._lxx_strong_number_for_lemma.cache_clear()
                try:
                    self.assertIsNone(_greek_strong_number("Δαυίδ"))
                    self.assertEqual(bible_data._tbesg_greek_strong_number("ΔΑΥΙΔ"), "G1138")
                    david = next(
                        word for word in _lxx_words("I Kings", 1, 1)
                        if word["form"] == "Δαυιδ"
                    )
                    self.assertEqual(david["morphology"].strong, "G1138")
                    self.assertIn("TBESG LXX fixture", david["morphology"].descricao)

                    gnt_missing, note = _gnt_words("Matthew", 1, 1)
                    david_in_gnt = next(
                        word for word in gnt_missing if word["lemma"] == "Δαυίδ"
                    )
                    self.assertIsNone(note)
                    self.assertEqual(david_in_gnt["morphology"].strong, "G1138")

                    gnt, note = _gnt_words("John", 3, 16)
                    love = next(word for word in gnt if word["form"] == "ἠγάπησεν")
                    self.assertIsNone(note)
                    self.assertEqual(love["morphology"].strong, "G25")
                    self.assertIn("TBESG GNT fixture", love["morphology"].descricao)
                    self.assertNotIn("<b>", love["morphology"].descricao)
                    self.assertIn("& plain text", love["morphology"].descricao)
                finally:
                    bible_data._tbesg_index.cache_clear()
                    bible_data._lxx_strong_pair_index.cache_clear()
                    bible_data._lxx_strong_number_for_lemma.cache_clear()

    def test_gnt_lxx_fallback_rejects_ambiguous_or_missing_candidates(self):
        lemma = "οὔ"
        keys = bible_data._tbesg_lemma_keys(lemma)
        bible_data._lxx_strong_number_for_lemma.cache_clear()
        try:
            with patch.object(
                bible_data,
                "_lxx_strong_pair_index",
                return_value={key: frozenset({"G3756", "G3757"}) for key in keys},
            ):
                self.assertIsNone(bible_data._lxx_strong_number_for_lemma(lemma))
            bible_data._lxx_strong_number_for_lemma.cache_clear()
            with patch.object(bible_data, "_lxx_strong_pair_index", return_value={}):
                self.assertIsNone(bible_data._lxx_strong_number_for_lemma(lemma))
        finally:
            bible_data._lxx_strong_number_for_lemma.cache_clear()

    def test_sbl_word_form_incrementally_fills_missing_lxx_lemma(self):
        words = _lxx_words("I Kings", 1, 2)
        fallback = next(word for word in words if word["form"] == "εἶπον")
        self.assertIsNone(_greek_strong_number(fallback["lemma"]))
        self.assertEqual(fallback["morphology"].strong, "G3004")
        self.assertEqual(fallback["morphology"].lema, "λέγω")
        self.assertIn("primary verb", fallback["morphology"].descricao)

    def test_gnt_tsv_alignment_groups_portuguese_and_greek_by_strong(self):
        detail = bible_data.verse_detail(bible_data.get_book(43), 3, 16)
        love = next(
            group for group in detail["gnt_alignment"]
            if group["greek"]["form"] == "ἀγαπάω"
        )
        world = next(
            group for group in detail["gnt_alignment"]
            if group["greek"]["form"] == "κόσμος"
        )
        only_begotten = next(
            group for group in detail["gnt_alignment"]
            if group["greek"]["form"] == "μονογενής"
        )
        self.assertEqual(love["port"], ("amou",))
        self.assertEqual(love["greek"]["morphology"].strong, "G25")
        self.assertEqual(world["port"], ("ao", "mundo"))
        self.assertEqual(only_begotten["port"], ("unigênito,",))
        self.assertEqual(
            " ".join(
                word for group in detail["gnt_alignment"] for word in group["port"]
            ),
            "Porque Deus amou ao mundo de tal maneira que deu o seu Filho "
            "unigênito, para que todo o que nele crê não pereça, mas tenha a "
            "vida eterna.",
        )

        response = self.client.get("/versiculo/43/3/16")
        html = response.get_data(as_text=True)
        self.assertIn("ἀγαπάω", html)
        self.assertIn("amou", html)
        self.assertIn("unigênito,", html)
        self.assertIn("G25", html)
        self.assertIn('id="aligned-gnt-word-3" role="tooltip"', html)
        self.assertIn("NOVO TESTAMENTO · GNT", html)
        self.assertIn('data-concordance="lxx" data-strong="G25"', html)
        self.assertNotIn('class="translation-card gnt-card"', html)
        self.assertIn('href="/versiculo/43/3/15"', html)
        self.assertIn('href="/versiculo/43/3/17"', html)

    def test_greek_concordances_group_verses_and_count_repeated_words(self):
        lxx_html = self.client.get("/versiculo/1/1/1").get_data(as_text=True)
        self.assertIn('data-concordance="gnt" data-strong="G1722"', lxx_html)

        gnt_data = self.client.get("/api/concordancia/gnt/G5207").get_json()
        matthew = next(book for book in gnt_data["books"] if book["book"] == "Mateus")
        chapter = next(item for item in matthew["chapters"] if item["chapter"] == 1)
        verse = next(item for item in chapter["verses"] if item["verse"] == 1)
        self.assertEqual(matthew["book_id"], 40)
        self.assertEqual(verse["study_verse"], 1)
        self.assertEqual(
            verse["ara_text"],
            "Livro da genealogia de Jesus Cristo, filho de Davi, filho de Abraão.",
        )
        self.assertEqual(verse["occurrences"], 2)
        self.assertEqual(sum(segment["highlight"] for segment in verse["segments"]), 2)
        self.assertEqual(
            chapter["occurrences"],
            sum(item["occurrences"] for item in chapter["verses"]),
        )
        self.assertEqual(
            matthew["occurrences"],
            sum(item["occurrences"] for item in matthew["chapters"]),
        )

        lxx_data = self.client.get("/api/concordancia/lxx/G5207").get_json()
        genesis = next(book for book in lxx_data["books"] if book["book"] == "Gênesis")
        genesis_chapter = next(item for item in genesis["chapters"] if item["chapter"] == 4)
        genesis_verse = next(item for item in genesis_chapter["verses"] if item["verse"] == 17)
        self.assertEqual(genesis["book_id"], 1)
        self.assertEqual(genesis_verse["study_verse"], 17)
        self.assertEqual(genesis_verse["occurrences"], 1)
        unmatched_verse = next(
            item
            for book in lxx_data["books"]
            for chapter in book["chapters"]
            for item in chapter["verses"]
            if (book["book"], chapter["chapter"], item["verse"])
            == ("Gênesis", 32, 33)
        )
        self.assertIsNone(unmatched_verse["study_verse"])
        self.assertEqual(
            len(genesis_chapter["verses"]),
            len({item["verse"] for item in genesis_chapter["verses"]}),
        )
        self.assertEqual(
            lxx_data["total_occurrences"],
            sum(book["occurrences"] for book in lxx_data["books"]),
        )

    def test_nt_strong_tsv_concordance_returns_port_text_and_nested_totals(self):
        response = self.client.get("/api/concordancia/nt-strong/G25")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        john = next(book for book in data["books"] if book["book"] == "João")
        chapter = next(item for item in john["chapters"] if item["chapter"] == 3)
        verse = next(item for item in chapter["verses"] if item["verse"] == 16)
        self.assertEqual(verse["occurrences"], 1)
        self.assertEqual(
            verse["port_text"],
            "Porque Deus amou ao mundo de tal maneira que deu o seu Filho "
            "unigênito, para que todo o que nele crê não pereça, mas tenha a "
            "vida eterna.",
        )
        self.assertTrue(all(40 <= book["book_id"] <= 66 for book in data["books"]))
        self.assertEqual(
            chapter["occurrences"],
            sum(item["occurrences"] for item in chapter["verses"]),
        )
        self.assertEqual(
            john["occurrences"],
            sum(item["occurrences"] for item in john["chapters"]),
        )
        self.assertEqual(
            data["total_occurrences"],
            sum(book["occurrences"] for book in data["books"]),
        )
        self.assertEqual(
            self.client.get("/api/concordancia/nt-strong/H25").status_code, 404
        )


if __name__ == "__main__":
    unittest.main()
