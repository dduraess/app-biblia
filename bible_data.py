import csv
import html
import logging
import os
import re
import sqlite3
import unicodedata
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from functools import lru_cache
from itertools import permutations
from pathlib import Path

from models import Capitulo, Expressao, Livro, Morfologia, Versiculo


DB_DIR = Path(__file__).resolve().parent / "db"
ARA_ALIGNMENT_PATH = DB_DIR / "alinha_ara.tsv"
TBESG_LEXICON_PATH = Path(
    os.environ.get(
        "TBESG_LEXICON_PATH",
        Path(__file__).resolve().parent.parent
        / "STEPBible-Data"
        / "Lexicons"
        / "TBESG - Translators Brief lexicon of Extended Strongs for Greek - STEPBible.org CC BY.txt",
    )
)
logger = logging.getLogger(__name__)
OSHB_BOOKS = (
    "Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy", "Joshua",
    "Judges", "Ruth", "I Samuel", "II Samuel", "I Kings", "II Kings",
    "I Chronicles", "II Chronicles", "Ezra", "Nehemiah", "Esther", "Job",
    "Psalms", "Proverbs", "Ecclesiastes", "Song of Solomon", "Isaiah",
    "Jeremiah", "Lamentations", "Ezekiel", "Daniel", "Hosea", "Joel",
    "Amos", "Obadiah", "Jonah", "Micah", "Nahum", "Habakkuk", "Zephaniah",
    "Haggai", "Zechariah", "Malachi",
)
LXX_BOOKS = {
    "Genesis": ("Gen",), "Exodus": ("Exod",), "Leviticus": ("Lev",),
    "Numbers": ("Num",), "Deuteronomy": ("Deut",), "Joshua": ("JoshA", "JoshB"),
    "Judges": ("JudgA", "JudgB"), "Ruth": ("Ruth",), "I Samuel": ("1Sam/K",),
    "II Samuel": ("2Sam/K",), "I Kings": ("1/3Kgs",), "II Kings": ("2/4Kgs",),
    "I Chronicles": ("1Chr",), "II Chronicles": ("2Chr",), "Ezra": ("2Esdr",),
    "Esther": ("Esth",), "Job": ("Job",), "Psalms": ("Ps",),
    "Proverbs": ("Prov",), "Ecclesiastes": ("Qoh",),
    "Song of Solomon": ("Cant",), "Isaiah": ("Isa",), "Jeremiah": ("Jer",),
    "Lamentations": ("Lam",), "Ezekiel": ("Ezek",), "Daniel": ("Dan",),
    "Hosea": ("Hos",), "Joel": ("Joel",), "Amos": ("Amos",),
    "Obadiah": ("Obad",), "Jonah": ("Jonah",), "Micah": ("Mic",),
    "Nahum": ("Nah",), "Habakkuk": ("Hab",), "Zephaniah": ("Zeph",),
    "Haggai": ("Hag",), "Zechariah": ("Zech",), "Malachi": ("Mal",),
}
GNT_BOOKS = {
    "Matthew": ("Matt", "Mt"), "Mark": ("Mark", "Mk"), "Luke": ("Luke", "Lk"),
    "John": ("John", "Jn"), "Acts": ("Acts",), "Romans": ("Rom",),
    "I Corinthians": ("1Cor",), "II Corinthians": ("2Cor",),
    "Galatians": ("Gal",), "Ephesians": ("Eph",), "Philippians": ("Phil",),
    "Colossians": ("Col",), "I Thessalonians": ("1Thess",),
    "II Thessalonians": ("2Thess",), "I Timothy": ("1Tim",),
    "II Timothy": ("2Tim",), "Titus": ("Titus",), "Philemon": ("Phlm",),
    "Hebrews": ("Heb",), "James": ("Jas",), "I Peter": ("1Pet",),
    "II Peter": ("2Pet",), "I John": ("1John",), "II John": ("2John",),
    "III John": ("3John",), "Jude": ("Jude",), "Revelation": ("Rev",),
}


@contextmanager
def connect(database):
    path = DB_DIR / database
    if not path.exists():
        raise FileNotFoundError(f"Base de dados não encontrada: {path.name}")
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        yield connection
    finally:
        connection.close()


def books():
    with connect("ARA.sqlite") as db:
        rows = db.execute(
            """SELECT b.id, b.name, b.book_reference_id, t.name
               FROM book b JOIN testament t ON t.id = b.testament_reference_id
               ORDER BY b.id"""
        ).fetchall()
    return [Livro(*row) for row in rows]


def get_book(book_id):
    return next((book for book in books() if book.id == book_id), None)


def chapters(book):
    with connect("ARA.sqlite") as db:
        rows = db.execute(
            "SELECT chapter, count(*) FROM verse WHERE book_id = ? GROUP BY chapter ORDER BY chapter",
            (book.id,),
        ).fetchall()
    return [Capitulo(book, row[0]) for row in rows]


def _verse_text(book, chapter, verse):
    with connect("ARA.sqlite") as db:
        row = db.execute(
            "SELECT text FROM verse WHERE book_id = ? AND chapter = ? AND verse = ?",
            (book.id, chapter, verse),
        ).fetchone()
    return row[0] if row else None


def _morphologies(rows, strong_codes=()):
    strong_by_number = {}
    codes = tuple(dict.fromkeys(code for code in strong_codes if code))
    if codes:
        placeholders = ",".join("?" for _ in codes)
        with connect("strongs.sqlite") as db:
            strong_by_number = {
                row[0]: row[1:] for row in db.execute(
                    f"SELECT number, lemma, xlit, pronounce, description FROM strongs WHERE number IN ({placeholders})",
                    codes,
                )
            }
    return [
        _morphology_with_greek_lexicon(lemma, code, strong_code, strong_by_number)
        for lemma, code, strong_code in rows
    ]


def _morphology_with_greek_lexicon(lemma, code, strong_code, strong_by_number):
    strong_entry = strong_by_number.get(strong_code, ("", "", "", ""))
    tbesg_entry = _tbesg_entry(strong_code, lemma) if strong_code else None
    dictionary_text = []
    if strong_entry[3]:
        dictionary_text.append(strong_entry[3])
    if tbesg_entry:
        for text in (tbesg_entry["gloss"], tbesg_entry["definition"]):
            if text and text not in dictionary_text:
                dictionary_text.append(text)
    return Morfologia(
        code or "",
        strong_entry[0] or (tbesg_entry["lemma"] if tbesg_entry else "") or lemma or "",
        strong_code or "",
        strong_entry[1] or (tbesg_entry["transliteration"] if tbesg_entry else ""),
        strong_entry[2] or "",
        " · ".join(dictionary_text),
    )


def _oshb_words(book_name, chapter, verse):
    with connect("OSHB.db") as db:
        rows = db.execute(
            """SELECT Form, Lemma, Morphology FROM Words
               WHERE BookName = ? AND Chapter = ? AND Verse = ? ORDER BY WordIndex""",
            (book_name, chapter, verse),
        ).fetchall()
    morphologies = _morphologies(
            [(lemma, morph, _strong_number(lemma)) for _, lemma, morph in rows],
            [_strong_number(lemma) for _, lemma, _ in rows],
    )
    return [
        {"form": form or "", "lemma": lemma or "", "morphology": morphology}
        for (form, lemma, _), morphology in zip(rows, morphologies)
    ]


@lru_cache(maxsize=1)
def _alignment_indexes():
    if not ARA_ALIGNMENT_PATH.is_file():
        raise FileNotFoundError(
            f"Arquivo de alinhamento não encontrado: {ARA_ALIGNMENT_PATH.name}"
        )

    hebrew_alignment = {}
    greek_alignment = {}
    with ARA_ALIGNMENT_PATH.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, delimiter="\t")
        required_fields = {
            "livro", "capitulo", "verso", "forma_hbr", "strong_hbr", "grego",
            "strong_grg", "port", "punct",
        }
        if not required_fields.issubset(reader.fieldnames or ()):
            raise ValueError(
                f"Colunas obrigatórias ausentes em {ARA_ALIGNMENT_PATH.name}"
            )

        active_key = None
        active_group = None
        for row in reader:
            book_id = int(row["livro"])
            if 1 <= book_id <= 39:
                form_field, strong_field = "forma_hbr", "strong_hbr"
                alignment = hebrew_alignment
            elif 40 <= book_id <= 66:
                form_field, strong_field = "grego", "strong_grg"
                alignment = greek_alignment
            else:
                continue
            key = (book_id, int(row["capitulo"]), int(row["verso"]))
            if key != active_key:
                active_key = key
                active_group = None

            form = row[form_field].strip()
            strong = row[strong_field].strip()
            if bool(form) != bool(strong):
                raise ValueError(
                    f"Forma e Strong incompatíveis no alinhamento de {key}"
                )
            if form:
                active_group = {"form": form, "strong": strong, "port": []}
                alignment.setdefault(key, []).append(active_group)
            elif active_group is None:
                raise ValueError(
                    f"Linha sem âncora no início do alinhamento de {key}"
                )

            port = row["port"].strip()
            if port:
                active_group["port"].append(
                    f"{port}{row['punct'].strip()}"
                )

    return hebrew_alignment, greek_alignment


def _ara_alignment_index():
    return _alignment_indexes()[0]


def _gnt_alignment_index():
    return _alignment_indexes()[1]


def _ara_hebrew_alignment(book_id, chapter, verse):
    groups = _ara_alignment_index().get((book_id, chapter, verse), ())
    if not groups:
        return []

    morphologies = _morphologies(
        [(group["form"], "", group["strong"]) for group in groups],
        [group["strong"] for group in groups],
    )
    return [
        {
            "port": tuple(group["port"]),
            "hebrew": {
                "form": group["form"],
                "lemma": morphology.lema,
                "morphology": morphology,
            },
        }
        for group, morphology in zip(groups, morphologies)
    ]


def _gnt_port_alignment(book_id, chapter, verse):
    groups = _gnt_alignment_index().get((book_id, chapter, verse), ())
    if not groups:
        return []

    morphologies = _morphologies(
        [(group["form"], "", group["strong"]) for group in groups],
        [group["strong"] for group in groups],
    )
    return [
        {
            "port": tuple(group["port"]),
            "greek": {
                "form": group["form"],
                "lemma": morphology.lema,
                "morphology": morphology,
            },
        }
        for group, morphology in zip(groups, morphologies)
    ]


@lru_cache(maxsize=1)
def _hebrew_strong_concordance_index():
    verses = {}
    by_strong = {}
    for key, groups in _ara_alignment_index().items():
        port_text = []
        occurrences = {}
        for group in groups:
            port_text.extend(group["port"])
            strong = group["strong"]
            occurrences[strong] = occurrences.get(strong, 0) + 1
        verse_entry = {
            "port_text": " ".join(port_text),
            "occurrences": occurrences,
        }
        verses[key] = verse_entry
        for strong, count in occurrences.items():
            by_strong.setdefault(strong, []).append((key, count))

    with connect("ARA.sqlite") as db:
        available_studies = {
            (book_id, chapter, verse)
            for book_id, chapter, verse in db.execute(
                "SELECT book_id, chapter, verse FROM verse WHERE book_id BETWEEN 1 AND 39"
            )
        }

    book_labels = {
        book.id: book.nome for book in books() if 1 <= book.id <= 39
    }
    return {
        "verses": verses,
        "by_strong": by_strong,
        "available_studies": available_studies,
        "book_labels": book_labels,
    }


def hebrew_strong_concordance(strong_number):
    if not re.fullmatch(r"H\d+", strong_number or ""):
        raise ValueError(f"Código Strong hebraico inválido: {strong_number}")

    index = _hebrew_strong_concordance_index()
    grouped_books = {}
    total_occurrences = 0
    verse_keys = index["by_strong"].get(strong_number, ())
    for key, occurrences in verse_keys:
        book_id, chapter, verse = key
        book = grouped_books.setdefault(
            book_id,
            {
                "book": index["book_labels"].get(book_id, str(book_id)),
                "book_id": book_id,
                "occurrences": 0,
                "chapters": {},
            },
        )
        chapter_data = book["chapters"].setdefault(
            chapter, {"chapter": chapter, "occurrences": 0, "verses": []}
        )
        port_text = index["verses"][key]["port_text"]
        chapter_data["verses"].append({
            "verse": verse,
            "study_verse": (
                verse if key in index["available_studies"] else None
            ),
            "port_text": port_text,
            "occurrences": occurrences,
        })
        book["occurrences"] += occurrences
        chapter_data["occurrences"] += occurrences
        total_occurrences += occurrences

    result_books = []
    for book_id in sorted(grouped_books):
        book = grouped_books[book_id]
        book["chapters"] = [
            book["chapters"][chapter]
            for chapter in sorted(book["chapters"])
        ]
        result_books.append(book)

    return {
        "strong": strong_number,
        "total_occurrences": total_occurrences,
        "verse_count": len(verse_keys),
        "books": result_books,
    }


@lru_cache(maxsize=1)
def _gnt_strong_concordance_index():
    verses = {}
    by_strong = {}
    for key, groups in _gnt_alignment_index().items():
        port_text = []
        occurrences = {}
        for group in groups:
            port_text.extend(group["port"])
            strong = _normalize_greek_strong_number(group["strong"])
            if not strong:
                continue
            occurrences[strong] = occurrences.get(strong, 0) + 1
        verses[key] = {
            "port_text": " ".join(port_text),
            "occurrences": occurrences,
        }
        for strong, count in occurrences.items():
            by_strong.setdefault(strong, []).append((key, count))

    with connect("ARA.sqlite") as db:
        available_studies = {
            (book_id, chapter, verse)
            for book_id, chapter, verse in db.execute(
                "SELECT book_id, chapter, verse FROM verse WHERE book_id BETWEEN 40 AND 66"
            )
        }

    book_labels = {
        book.id: book.nome for book in books() if 40 <= book.id <= 66
    }
    return {
        "verses": verses,
        "by_strong": by_strong,
        "available_studies": available_studies,
        "book_labels": book_labels,
    }


def gnt_strong_concordance(strong_number):
    normalized_number = _normalize_greek_strong_number(strong_number)
    if not normalized_number:
        raise ValueError(f"Código Strong grego inválido: {strong_number}")

    index = _gnt_strong_concordance_index()
    grouped_books = {}
    total_occurrences = 0
    verse_keys = index["by_strong"].get(normalized_number, ())
    for key, occurrences in verse_keys:
        book_id, chapter, verse = key
        book = grouped_books.setdefault(
            book_id,
            {
                "book": index["book_labels"].get(book_id, str(book_id)),
                "book_id": book_id,
                "occurrences": 0,
                "chapters": {},
            },
        )
        chapter_data = book["chapters"].setdefault(
            chapter, {"chapter": chapter, "occurrences": 0, "verses": []}
        )
        chapter_data["verses"].append({
            "verse": verse,
            "study_verse": (
                verse if key in index["available_studies"] else None
            ),
            "port_text": index["verses"][key]["port_text"],
            "occurrences": occurrences,
        })
        book["occurrences"] += occurrences
        chapter_data["occurrences"] += occurrences
        total_occurrences += occurrences

    result_books = []
    for book_id in sorted(grouped_books):
        book = grouped_books[book_id]
        book["chapters"] = [
            book["chapters"][chapter]
            for chapter in sorted(book["chapters"])
        ]
        result_books.append(book)

    return {
        "strong": normalized_number,
        "total_occurrences": total_occurrences,
        "verse_count": len(verse_keys),
        "books": result_books,
    }


def _lxx_words(book_name, chapter, verse):
    names = LXX_BOOKS.get(book_name)
    if not names:
        return []
    placeholders = ",".join("?" for _ in names)
    with connect("lxx.db") as db:
        rows = db.execute(
            f"""SELECT word, word_root, morphology FROM content
                WHERE book_name IN ({placeholders}) AND chapter_nr = ? AND verse_nr = ?
                ORDER BY CASE book_name {''.join(f' WHEN ? THEN {i}' for i, _ in enumerate(names))} ELSE 999 END, word_nr""",
            (*names, chapter, verse, *names),
        ).fetchall()
    strong_codes = [
        _lxx_strong_number_for_word(form, lemma)
        for form, lemma, _ in rows
    ]
    morphologies = _morphologies(
        [(lemma, morph, strong) for (_, lemma, morph), strong in zip(rows, strong_codes)],
        strong_codes,
    )
    return [
        {"form": form, "lemma": lemma, "morphology": morphology}
        for (form, lemma, _), morphology in zip(rows, morphologies)
    ]


def _normalize_greek_lemma(lemma):
    normalized = unicodedata.normalize("NFD", lemma.casefold())
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn")


def _tokenize_greek_lemma(lemma):
    return re.findall(r"[^\W\d_]+", _normalize_greek_lemma(lemma), re.UNICODE)


@lru_cache(maxsize=32768)
def _tbesg_lemma_keys(lemma):
    tokens = _tokenize_greek_lemma(lemma or "")
    return frozenset(
        "".join(token_order) for token_order in permutations(tokens)
    ) if tokens else frozenset()


def _normalize_greek_strong_number(number):
    match = re.fullmatch(r"G0*(\d+)", number or "")
    return f"G{int(match.group(1))}" if match else None


def _plain_dictionary_text(value):
    text = re.sub(r"<br\s*/?>", " ", value or "", flags=re.IGNORECASE)
    text = re.sub(r"<[^>]*>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


@lru_cache(maxsize=1)
def _tbesg_index():
    if not TBESG_LEXICON_PATH.is_file():
        logger.warning(
            "TBESG lexicon not found at %s; Greek dictionary enrichment is unavailable.",
            TBESG_LEXICON_PATH,
        )
        return {}, {}

    entries_by_number = {}
    numbers_by_lemma = {}
    with TBESG_LEXICON_PATH.open(encoding="utf-8-sig", newline="") as lexicon:
        for fields in csv.reader(lexicon, delimiter="\t"):
            if len(fields) < 8:
                continue
            number = _normalize_greek_strong_number(fields[0])
            if not number:
                continue
            lemmas = tuple(part.strip() for part in fields[3].split(",") if part.strip())
            lemma_keys = frozenset(
                key for candidate in lemmas for key in _tbesg_lemma_keys(candidate)
            )
            entry = {
                "lemma": lemmas[0] if lemmas else "",
                "lemmas": lemmas,
                "lemma_keys": lemma_keys,
                "transliteration": fields[4].strip(),
                "gloss": fields[6].strip(),
                "definition": _plain_dictionary_text(fields[7]),
            }
            entries_by_number.setdefault(number, []).append(entry)
            for key in lemma_keys:
                numbers_by_lemma.setdefault(key, set()).add(number)

    if not entries_by_number:
        raise ValueError(f"TBESG lexicon contains no valid entries: {TBESG_LEXICON_PATH}")
    return entries_by_number, numbers_by_lemma


def _tbesg_greek_strong_number(lemma):
    _, numbers_by_lemma = _tbesg_index()
    candidates = {
        number
        for key in _tbesg_lemma_keys(lemma)
        for number in numbers_by_lemma.get(key, ())
    }
    return next(iter(candidates)) if len(candidates) == 1 else None


def _tbesg_entry(strong_code, lemma):
    number = _normalize_greek_strong_number(strong_code)
    if not number:
        return None
    entries_by_number, _ = _tbesg_index()
    entries = entries_by_number.get(number, ())
    if not entries:
        return None

    lemma_keys = _tbesg_lemma_keys(lemma)
    matching = [
        entry for entry in entries
        if lemma_keys.intersection(entry["lemma_keys"])
    ]
    if matching:
        return matching[0]
    return entries[0] if len(entries) == 1 else None


@lru_cache(maxsize=1)
def _greek_strong_index():
    with connect("strongs.sqlite") as db:
        rows = db.execute(
            """SELECT number, lemma FROM strongs
               WHERE number LIKE 'G%' AND lemma IS NOT NULL AND lemma <> ''"""
        ).fetchall()
    exact = {}
    normalized = {}
    tokenized = {}
    for number, lemma in rows:
        exact.setdefault(lemma, []).append(number)
        normalized.setdefault(_normalize_greek_lemma(lemma), []).append(number)
        tokens = _tokenize_greek_lemma(lemma)
        if tokens:
            tokenized.setdefault("".join(tokens), []).append(number)
    return exact, normalized, tokenized


def _greek_strong_number(lemma):
    exact, normalized, tokenized = _greek_strong_index()
    exact_candidates = exact.get(lemma, ())
    if len(exact_candidates) == 1:
        return exact_candidates[0]
    if exact_candidates:
        return None
    candidates = normalized.get(_normalize_greek_lemma(lemma), ())
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        return None
    tokens = _tokenize_greek_lemma(lemma)
    tokenized_candidates = {
        number
        for token_order in permutations(tokens)
        for number in tokenized.get("".join(token_order), ())
    }
    return next(iter(tokenized_candidates)) if len(tokenized_candidates) == 1 else None


@lru_cache(maxsize=1)
def _sbl_greek_strong_index():
    database = "sbl.db" if (DB_DIR / "sbl.db").is_file() else "gnt.db"
    with connect(database) as db:
        tables = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "bible" not in tables:
            raise ValueError(f"A base {database} não contém a tabela bible.")
        columns = {row[1] for row in db.execute('PRAGMA table_info("bible")')}
        if not {"content"}.issubset(columns):
            raise ValueError(f"A tabela bible de {database} não contém a coluna content.")
        if database == "gnt.db":
            if "metadata" not in tables:
                raise ValueError("Não foi possível confirmar que gnt.db contém o texto SBLGNT.")
            metadata = dict(db.execute("SELECT k, v FROM metadata"))
            if metadata.get("abbrev") != "SBLGNT":
                raise ValueError("gnt.db não está identificado como SBLGNT.")
        xml_rows = db.execute(
            "SELECT content FROM bible WHERE content IS NOT NULL"
        ).fetchall()
        with connect("strongs.sqlite") as strongs_db:
            valid_numbers = {
                row[0] for row in strongs_db.execute(
                    "SELECT number FROM strongs WHERE number LIKE 'G%'"
                )
            }

    by_form = {}
    for (xml_content,) in xml_rows:
        root = ET.fromstring(xml_content)
        for element in root.iter("w"):
            form = "".join(element.itertext()).strip()
            strong_value = element.get("strongs", "").strip()
            if not form or not re.fullmatch(r"\d{5}", strong_value):
                continue
            number = f"G{int(strong_value)}"
            if number not in valid_numbers or f"{int(number[1:]):05d}" != strong_value:
                continue
            by_form.setdefault(form, set()).add(number)
    return {
        form: next(iter(numbers))
        for form, numbers in by_form.items()
        if len(numbers) == 1
    }


def _sbl_greek_strong_number(form):
    return _sbl_greek_strong_index().get(form)


def _lxx_strong_number_for_word(form, lemma):
    strong_number = _greek_strong_number(lemma)
    if strong_number is None:
        strong_number = _sbl_greek_strong_number(form)
    if strong_number is None:
        strong_number = _tbesg_greek_strong_number(lemma)
    return strong_number


@lru_cache(maxsize=1)
def _lxx_strong_pair_index():
    book_names = tuple(dict.fromkeys(
        name for aliases in LXX_BOOKS.values() for name in aliases
    ))
    placeholders = ",".join("?" for _ in book_names)
    with connect("lxx.db") as db:
        rows = db.execute(
            f"""SELECT word, word_root FROM content
                WHERE book_name IN ({placeholders})""",
            book_names,
        ).fetchall()

    pairs_by_lemma = {}
    resolved_by_word = {}
    for form, lemma in rows:
        pair = (form, lemma)
        if pair not in resolved_by_word:
            resolved_by_word[pair] = _lxx_strong_number_for_word(form, lemma)
        strong_number = resolved_by_word[pair]
        if strong_number is None:
            continue
        for key in _tbesg_lemma_keys(lemma):
            pairs_by_lemma.setdefault(key, set()).add(strong_number)

    return {
        key: frozenset(numbers)
        for key, numbers in pairs_by_lemma.items()
    }


@lru_cache(maxsize=4096)
def _lxx_strong_number_for_lemma(lemma):
    pair_index = _lxx_strong_pair_index()
    candidates = {
        number
        for key in _tbesg_lemma_keys(lemma)
        for number in pair_index.get(key, ())
    }
    return next(iter(candidates)) if len(candidates) == 1 else None


def _gnt_words(book_name, chapter, verse):
    names = GNT_BOOKS.get(book_name)
    if not names:
        return [], "não há mapeamento para este livro"
    with connect("gnt.db") as db:
        tables = [
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        if not tables:
            return [], "a base gnt.db está vazia"
        if "bible" in tables:
            columns = {row[1] for row in db.execute('PRAGMA table_info("bible")')}
            if not {"book", "chapter", "verse", "content"}.issubset(columns):
                return [], "o esquema XML da tabela bible não é reconhecido"
            placeholders = ",".join("?" for _ in names)
            row = db.execute(
                f"""SELECT content FROM bible WHERE book IN ({placeholders})
                    AND chapter = ? AND verse = ? LIMIT 1""",
                (*names, chapter, verse),
            ).fetchone()
            if not row:
                return [], None
            root = ET.fromstring(row[0])
            tokens = []
            for element in root.iter("w"):
                form = "".join(element.itertext()).strip()
                lemma = element.get("lemma", "")
                morphology = " ".join(
                    part for part in (element.get("pos", ""), element.get("morph", "")) if part
                )
                strong = _gnt_strong_number(element)
                tokens.append((form, lemma, morphology, strong or None))
            morphologies = _morphologies(
                [(lemma, morphology, strong) for _, lemma, morphology, strong in tokens],
                [strong for _, _, _, strong in tokens],
            )
            return [
                {"form": form, "lemma": lemma, "morphology": morphology}
                for (form, lemma, _, _), morphology in zip(tokens, morphologies)
            ], None
        table = "content" if "content" in tables else tables[0]
        columns = {row[1] for row in db.execute(f'PRAGMA table_info("{table}")')}
        candidates = {
            "book": ("book_name", "BookName", "book"),
            "chapter": ("chapter_nr", "Chapter", "chapter"),
            "verse": ("verse_nr", "Verse", "verse"),
            "index": ("word_nr", "WordIndex", "word_index"),
            "form": ("word", "Form", "form"),
            "lemma": ("word_root", "Lemma", "lemma"),
            "morph": ("morphology", "Morphology"),
            "strong": ("strongs", "Strong", "strong"),
        }
        selected = {
            key: next((name for name in values if name in columns), None)
            for key, values in candidates.items()
        }
        if any(selected[key] is None for key in ("book", "chapter", "verse", "form")):
            return [], "o esquema de gnt.db não é reconhecido"
        placeholders = ",".join("?" for _ in names)
        order = f' ORDER BY "{selected["index"]}"' if selected["index"] else ""
        fields = [
            selected["form"], selected["lemma"], selected["morph"], selected["strong"]
        ]
        exprs = [f'"{field}"' if field else "''" for field in fields]
        rows = db.execute(
            f'''SELECT {", ".join(exprs)} FROM "{table}"
                WHERE "{selected["book"]}" IN ({placeholders})
                AND "{selected["chapter"]}" = ? AND "{selected["verse"]}" = ?{order}''',
            (*names, chapter, verse),
        ).fetchall()
    tokens = []
    for form, lemma, morph, raw_strong in rows:
        digits = re.search(r"\d+", str(raw_strong or ""))
        strong = f"G{int(digits.group())}" if digits else None
        if strong is None:
            strong = _lxx_strong_number_for_lemma(lemma or "")
        tokens.append((form or "", lemma or "", morph or "", strong))
    morphologies = _morphologies(
        [(lemma, morph, strong) for _, lemma, morph, strong in tokens],
        [strong for _, _, _, strong in tokens],
    )
    return [
        {"form": form, "lemma": lemma, "morphology": morphology}
        for (form, lemma, _, _), morphology in zip(tokens, morphologies)
    ], None


def _gnt_strong_number(element):
    strong = element.get("strongs", "").strip()
    if strong:
        digits = re.search(r"\d+", strong)
        return f"G{int(digits.group())}" if digits else strong
    return _lxx_strong_number_for_lemma(element.get("lemma", ""))


@lru_cache(maxsize=2)
def _greek_concordance_index(corpus):
    if corpus == "lxx":
        corpus_books = LXX_BOOKS
    elif corpus == "gnt":
        corpus_books = GNT_BOOKS
    else:
        raise ValueError(f"Corpus grego não reconhecido: {corpus}")

    alias_to_book = {
        alias: book_name
        for book_name, aliases in corpus_books.items()
        for alias in aliases
    }
    placeholders = ",".join("?" for _ in alias_to_book)
    verses = {}

    if corpus == "lxx":
        resolved_by_word = {}
        with connect("lxx.db") as db:
            rows = db.execute(
                f"""SELECT book_name, chapter_nr, verse_nr, word, word_root
                    FROM content WHERE book_name IN ({placeholders})
                    ORDER BY book_name, chapter_nr, verse_nr, word_nr""",
                tuple(alias_to_book),
            )
            for source_book, chapter, verse, form, lemma in rows:
                book_name = alias_to_book[source_book]
                chapter = _concordance_number(chapter)
                verse = _concordance_number(verse)
                key = (book_name, chapter, verse)
                entry = verses.setdefault(key, {"segments": [], "counts": {}})
                if entry["segments"]:
                    _append_concordance_segment(entry["segments"], " ", None)
                pair = (form, lemma)
                if pair not in resolved_by_word:
                    resolved_by_word[pair] = _lxx_strong_number_for_word(form, lemma)
                strong_number = resolved_by_word[pair]
                _append_concordance_segment(entry["segments"], form, strong_number)
                if strong_number:
                    entry["counts"][strong_number] = (
                        entry["counts"].get(strong_number, 0) + 1
                    )
    else:
        with connect("gnt.db") as db:
            rows = db.execute(
                "SELECT book, chapter, verse, content FROM bible ORDER BY book, chapter, verse"
            )
            for source_book, chapter, verse, content in rows:
                book_name = alias_to_book.get(source_book)
                if book_name is None:
                    continue
                chapter = _concordance_number(chapter)
                verse = _concordance_number(verse)
                key = (book_name, chapter, verse)
                entry = verses.setdefault(key, {"segments": [], "counts": {}})
                root = ET.fromstring(content)
                if root.text:
                    _append_concordance_segment(entry["segments"], root.text, None)
                for element in root:
                    if element.tag == "w":
                        text = "".join(element.itertext())
                        strong_number = _gnt_strong_number(element)
                        _append_concordance_segment(
                            entry["segments"], text, strong_number
                        )
                        if strong_number:
                            entry["counts"][strong_number] = (
                                entry["counts"].get(strong_number, 0) + 1
                            )
                    else:
                        text = "".join(element.itertext())
                        _append_concordance_segment(entry["segments"], text, None)
                    if element.tail:
                        _append_concordance_segment(
                            entry["segments"], element.tail, None
                        )

    book_labels = {}
    book_ids = {}
    for book in books():
        if corpus == "lxx" and book.id <= len(OSHB_BOOKS):
            book_name = OSHB_BOOKS[book.id - 1]
        elif corpus == "gnt" and book.id >= 40:
            book_name = _english_nt_book(book.id)
        else:
            continue
        book_labels[book_name] = book.nome
        book_ids[book_name] = book.id

    book_order = {book_name: index for index, book_name in enumerate(corpus_books)}
    with connect("ARA.sqlite") as db:
        available_studies = {
            (book_id, chapter, verse): text
            for book_id, chapter, verse, text in db.execute(
                "SELECT book_id, chapter, verse, text FROM verse"
            )
        }
    by_strong = {}
    for key, entry in verses.items():
        for strong_number in entry["counts"]:
            by_strong.setdefault(strong_number, []).append(key)
    for keys in by_strong.values():
        keys.sort(key=lambda key: (
            book_order[key[0]],
            _concordance_number_sort_key(key[1]),
            _concordance_number_sort_key(key[2]),
        ))

    return {
        "verses": verses,
        "by_strong": by_strong,
        "book_labels": book_labels,
        "book_ids": book_ids,
        "book_order": book_order,
        "available_studies": available_studies,
    }


def _append_concordance_segment(segments, text, strong_number):
    if not text:
        return
    if segments and segments[-1][1] == strong_number:
        previous_text, _ = segments[-1]
        segments[-1] = (previous_text + text, strong_number)
    else:
        segments.append((text, strong_number))


def _concordance_number(value):
    text = str(value)
    return int(text) if text.isdecimal() else text


def _concordance_number_sort_key(value):
    match = re.fullmatch(r"(\d+)(.*)", str(value))
    if match:
        return 0, int(match.group(1)), match.group(2).casefold()
    return 1, str(value).casefold(), ""


def _concordance_study_verse(index, book_name, chapter, verse):
    match = re.match(r"(\d+)", str(verse))
    book_id = index["book_ids"].get(book_name)
    if not match or book_id is None or not isinstance(chapter, int):
        return None
    study_verse = int(match.group(1))
    return (
        study_verse
        if (book_id, chapter, study_verse) in index["available_studies"]
        else None
    )


def greek_concordance(corpus, strong_number):
    normalized_number = _normalize_greek_strong_number(strong_number)
    if not normalized_number:
        raise ValueError(f"Código Strong grego inválido: {strong_number}")

    index = _greek_concordance_index(corpus)
    grouped_books = {}
    total_occurrences = 0
    verse_keys = index["by_strong"].get(normalized_number, ())
    for key in verse_keys:
        book_name, chapter, verse_number = key
        entry = index["verses"][key]
        occurrences = entry["counts"][normalized_number]
        book = grouped_books.setdefault(
            book_name,
            {
                "book": index["book_labels"].get(book_name, book_name),
                "book_id": index["book_ids"].get(book_name),
                "occurrences": 0,
                "chapters": {},
            },
        )
        chapter_data = book["chapters"].setdefault(
            chapter, {"chapter": chapter, "occurrences": 0, "verses": []}
        )
        study_verse = _concordance_study_verse(
            index, book_name, chapter, verse_number
        )
        book_id = index["book_ids"].get(book_name)
        ara_text = (
            index["available_studies"].get((book_id, chapter, study_verse), "")
            if study_verse is not None and book_id is not None
            else ""
        )
        chapter_data["verses"].append({
            "verse": verse_number,
            "study_verse": study_verse,
            "ara_text": ara_text,
            "occurrences": occurrences,
            "segments": [
                {"text": text, "highlight": number == normalized_number}
                for text, number in entry["segments"]
            ],
        })
        book["occurrences"] += occurrences
        chapter_data["occurrences"] += occurrences
        total_occurrences += occurrences

    result_books = []
    for book_name in sorted(
        grouped_books, key=lambda name: index["book_order"][name]
    ):
        book = grouped_books[book_name]
        book["chapters"] = [
            book["chapters"][chapter]
            for chapter in sorted(
                book["chapters"], key=_concordance_number_sort_key
            )
        ]
        result_books.append(book)

    return {
        "strong": normalized_number,
        "total_occurrences": total_occurrences,
        "verse_count": len(verse_keys),
        "books": result_books,
    }


def verse_detail(book, chapter, verse):
    text = _verse_text(book, chapter, verse)
    if text is None:
        return None
    source_name = OSHB_BOOKS[book.id - 1] if book.id <= 39 else None
    alignment = (
        _ara_hebrew_alignment(book.id, chapter, verse)
        if source_name else []
    )
    gnt_alignment = (
        _gnt_port_alignment(book.id, chapter, verse)
        if book.id >= 40 else []
    )
    if alignment:
        hebrew = [group["hebrew"] for group in alignment]
    elif source_name:
        hebrew = _oshb_words(source_name, chapter, verse)
    else:
        hebrew = []
    alignment_note = (
        "Alinhamento ARA–hebraico indisponível neste versículo; "
        "exibindo o hebraico da base OSHB."
        if source_name and not alignment else None
    )
    greek_lxx = _lxx_words(source_name, chapter, verse) if source_name else []
    greek_gnt, gnt_note = _gnt_words(_english_nt_book(book.id), chapter, verse) if book.id >= 40 else ([], None)
    with connect("ARA.sqlite") as db:
        verse_keys = db.execute(
            "SELECT book_id, chapter, verse FROM verse "
            "ORDER BY book_id, chapter, verse"
        ).fetchall()
    current_index = next(
        (
            index
            for index, key in enumerate(verse_keys)
            if key == (book.id, chapter, verse)
        ),
        None,
    )
    previous_verse = None
    next_verse = None
    if current_index is not None:
        if current_index > 0:
            previous_verse = dict(
                zip(("book_id", "chapter", "verse"), verse_keys[current_index - 1])
            )
        if current_index + 1 < len(verse_keys):
            next_verse = dict(
                zip(("book_id", "chapter", "verse"), verse_keys[current_index + 1])
            )
    return {
        "verse": Versiculo(book, chapter, verse, text, tuple(hebrew)),
        "hebrew": hebrew,
        "alignment": alignment,
        "gnt_alignment": gnt_alignment,
        "alignment_note": alignment_note,
        "lxx": greek_lxx,
        "gnt": greek_gnt,
        "gnt_note": gnt_note,
        "previous_verse": previous_verse,
        "next_verse": next_verse,
    }


def _english_nt_book(book_id):
    names = (
        "Matthew", "Mark", "Luke", "John", "Acts", "Romans", "I Corinthians",
        "II Corinthians", "Galatians", "Ephesians", "Philippians", "Colossians",
        "I Thessalonians", "II Thessalonians", "I Timothy", "II Timothy", "Titus",
        "Philemon", "Hebrews", "James", "I Peter", "II Peter", "I John",
        "II John", "III John", "Jude", "Revelation",
    )
    index = book_id - 40
    return names[index] if 0 <= index < len(names) else ""


def _normalize(value):
    normalized = unicodedata.normalize("NFD", value.casefold())
    return "".join(
        char for char in normalized
        if unicodedata.category(char) != "Mn" and char != "/"
    )


def _strong_number(lemma):
    match = re.search(r"(?:^|/)([HG]\d+)$", lemma or "")
    return match.group(1) if match else None


def search_ara(query, limit=30):
    with connect("ARA.sqlite") as db:
        rows = db.execute(
            """SELECT b.id, b.name, v.chapter, v.verse, v.text
               FROM verse v JOIN book b ON b.id = v.book_id
               WHERE v.text LIKE ? COLLATE NOCASE
               ORDER BY b.id, v.chapter, v.verse LIMIT ?""",
            (f"%{query}%", limit),
        ).fetchall()
    return [
        {"book": Livro(row[0], row[1], row[0], ""), "chapter": row[2], "number": row[3], "text": row[4]}
        for row in rows
    ]


def search_reference(query):
    match = re.fullmatch(r"\s*(.+?)\s+(\d+)\s*:\s*(\d+)\s*", query)
    if not match:
        return None
    book_query, chapter, verse = match.groups()
    normalized = _normalize(book_query).strip()
    found = next((b for b in books() if _normalize(b.nome) == normalized), None)
    if not found:
        return None
    return verse_detail(found, int(chapter), int(verse))


def search_expression(query, limit=25):
    expression = Expressao(tuple(query.split()))
    target = tuple(_normalize(word) for word in expression.palavras)
    if any(not word for word in target):
        return []
    with connect("OSHB.db") as db:
        rows = db.execute(
            """SELECT BookName, Chapter, Verse, WordIndex, Form, Lemma, Morphology
               FROM Words ORDER BY BookName, Chapter, Verse, WordIndex"""
        ).fetchall()
    matches = []
    current_reference = None
    current_words = []
    for row in rows:
        reference = (row[0], row[1], row[2])
        if reference != current_reference:
            current_reference, current_words = reference, []
        current_words.append(row)
        if len(current_words) > len(target):
            current_words.pop(0)
        if len(current_words) == len(target) and tuple(
            _normalize(word[4] or "") for word in current_words
        ) == target:
            matches.append((row[0], row[1], row[2], tuple(current_words)))
    name_to_book = {OSHB_BOOKS[index]: book for index, book in enumerate(books()[:39])}
    matches.sort(key=lambda item: (name_to_book[item[0]].id, item[1], item[2]))
    results = []
    for source_name, chapter, verse, words in matches[:limit]:
        detail = verse_detail(name_to_book[source_name], chapter, verse)
        if detail:
            detail["match"] = words
            results.append(detail)
    return results
