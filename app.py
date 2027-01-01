import re

from flask import Flask, abort, jsonify, render_template, request, url_for

from bible_data import (
    books,
    chapter_verses,
    chapters,
    greek_concordance,
    get_book,
    gnt_strong_concordance,
    hebrew_strong_concordance,
    search_ara,
    search_reference,
    verse_detail,
)


app = Flask(__name__)


@app.get("/")
def home():
    return render_template("home.html", books=books(), query="")


@app.get("/livro/<int:book_id>")
def show_book(book_id):
    book = get_book(book_id)
    if not book:
        abort(404)
    return render_template("book.html", book=book, chapters=chapters(book))


@app.get("/livro/<int:book_id>/<int:chapter>")
def show_chapter(book_id, chapter):
    book = get_book(book_id)
    if not book:
        abort(404)
    numbers = [item.numero for item in chapters(book)]
    if chapter not in numbers:
        abort(404)
    position = numbers.index(chapter)
    return render_template(
        "chapter.html", book=book, chapter=chapter,
        verses=chapter_verses(book, chapter),
        previous=numbers[position - 1] if position > 0 else None,
        next=numbers[position + 1] if position + 1 < len(numbers) else None,
    )


@app.get("/versiculo/<int:book_id>/<int:chapter>/<int:verse>")
def show_verse(book_id, chapter, verse):
    book = get_book(book_id)
    if not book:
        abort(404)
    detail = verse_detail(book, chapter, verse)
    if not detail:
        abort(404)
    return render_template("verse.html", **detail)


@app.get("/api/concordancia/<corpus>/<strong>")
def show_greek_concordance(corpus, strong):
    try:
        if corpus == "hebrew":
            if not re.fullmatch(r"H0*\d{1,6}", strong):
                abort(404)
            return jsonify(hebrew_strong_concordance(strong))
        if corpus == "nt-strong":
            if not re.fullmatch(r"G0*\d{1,6}", strong):
                abort(404)
            return jsonify(gnt_strong_concordance(strong))
        if corpus not in {"lxx", "gnt"} or not re.fullmatch(r"G0*\d{1,6}", strong):
            abort(404)
        return jsonify(greek_concordance(corpus, strong))
    except ValueError:
        abort(404)


@app.get("/buscar")
def search():
    query = request.args.get("q", "").strip()
    if not query:
        return render_template(
            "search.html", query=query, reference=None, reference_error=False, results=[]
        )
    reference = search_reference(query)
    results = [] if reference else search_ara(query)
    reference_error = bool(re.fullmatch(r".+?\s+\d+\s*:\s*\d+", query)) and reference is None
    return render_template(
        "search.html", query=query, reference=reference,
        reference_error=reference_error, results=results,
    )


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


@app.errorhandler(OverflowError)
def overflow_error(_error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run()
