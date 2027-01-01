from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
import sqlite3


TRANSLATIONS = ("ARA", "ACF", "ARC")
TRANSLATION_DATABASES = {
    "ARA": "ARA.sqlite",
    "ACF": "ACF.sqlite",
    "ARC": "ARC.sqlite",
}
SPECIAL_TOKENS = ("<pad>", "<bos>", "<eos>", "<unk>")
PAD_ID, BOS_ID, EOS_ID, UNK_ID = range(len(SPECIAL_TOKENS))


@dataclass(frozen=True)
class TrainingExample:
    translation: str
    book_id: int
    chapter: int
    verse: int
    source: str
    target: str


class VerseCorpus:
    def __init__(self, database_dir=None):
        self.database_dir = Path(database_dir or Path(__file__).resolve().parent / "db")
        self._stack = ExitStack()
        self._translations = {}
        try:
            for translation, filename in TRANSLATION_DATABASES.items():
                path = self.database_dir / filename
                self._translations[translation] = self._connect(path)
            self._hebrew = self._connect(self.database_dir / "OSHB.db")
        except Exception:
            self._stack.close()
            raise

    def _connect(self, path):
        if not path.is_file():
            self._stack.close()
            raise FileNotFoundError(f"Base de dados não encontrada: {path}")
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        self._stack.callback(connection.close)
        return connection

    def close(self):
        self._stack.close()

    def __enter__(self):
        return self

    def __exit__(self, exception_type, exception, traceback):
        self.close()

    def chapters(self, book_id):
        self._validate_book_id(book_id)
        chapters = set()
        for connection in self._translations.values():
            chapters.update(
                row[0]
                for row in connection.execute(
                    "SELECT DISTINCT chapter FROM verse WHERE book_id = ?",
                    (book_id,),
                )
            )
        return sorted(chapters)

    def seed_examples(self):
        return self.chapter_examples(1, 1, verses={1})

    def chapter_examples(self, book_id, chapter, verses=None):
        self._validate_book_id(book_id)
        selected_verses = None if verses is None else sorted(set(verses))
        if selected_verses == []:
            return [], 0
        hebrew_by_verse = {}
        for verse, form in self._hebrew.execute(
            """SELECT Verse, Form FROM Words
               WHERE nr_sq_livro = ? AND Chapter = ?
               ORDER BY Verse, WordIndex""",
            (book_id, chapter),
        ):
            if form:
                hebrew_by_verse.setdefault(verse, []).append(form)

        examples = []
        unmatched = 0
        for translation, connection in self._translations.items():
            query = (
                "SELECT verse, text FROM verse "
                "WHERE book_id = ? AND chapter = ?"
            )
            parameters = [book_id, chapter]
            if selected_verses is not None:
                placeholders = ",".join("?" for _ in selected_verses)
                query += f" AND verse IN ({placeholders})"
                parameters.extend(selected_verses)
            query += " ORDER BY verse"
            for verse, text in connection.execute(query, parameters):
                forms = hebrew_by_verse.get(verse)
                if not text or not forms:
                    unmatched += 1
                    continue
                examples.append(
                    TrainingExample(
                        translation,
                        book_id,
                        chapter,
                        verse,
                        text,
                        " ".join(forms),
                    )
                )
        return examples, unmatched

    def vocabulary(self):
        characters = set()
        for connection in self._translations.values():
            for (text,) in connection.execute(
                "SELECT text FROM verse WHERE book_id BETWEEN 1 AND 39"
            ):
                if text:
                    characters.update(text)
        for (form,) in self._hebrew.execute(
            "SELECT Form FROM Words WHERE nr_sq_livro BETWEEN 1 AND 39"
        ):
            if form:
                characters.update(form)
        return list(SPECIAL_TOKENS) + sorted(characters)

    @staticmethod
    def _validate_book_id(book_id):
        if not 1 <= book_id <= 39:
            raise ValueError("O treinamento hebraico aceita apenas os livros 1 a 39.")
