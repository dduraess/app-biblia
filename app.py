import re

from flask import Flask, abort, jsonify, render_template, request, url_for

from bible_data import (
    books,
    chapters,
    greek_concordance,
    get_book,
    gnt_strong_concordance,
    hebrew_strong_concordance,
    search_ara,
    search_expression,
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
    available = chapters(book)
    if chapter not in {item.numero for item in available}:
        abort(404)
    from bible_data import connect
    from models import Versiculo
    with connect("ARA.sqlite") as db:
        rows = db.execute(
            "SELECT verse, text FROM verse WHERE book_id = ? AND chapter = ? ORDER BY verse",
            (book.id, chapter),
        ).fetchall()
    verses = [Versiculo(book, chapter, number, text) for number, text in rows]
    return render_template(
        "chapter.html", book=book, chapter=chapter, verses=verses,
        previous=chapter - 1 if chapter > 1 else None,
        next=chapter + 1 if chapter < len(available) else None,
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
    if corpus == "hebrew":
        if not re.fullmatch(r"H\d+", strong):
            abort(404)
        return jsonify(hebrew_strong_concordance(strong))
    if corpus == "nt-strong":
        if not re.fullmatch(r"G\d+", strong):
            abort(404)
        return jsonify(gnt_strong_concordance(strong))
    if corpus not in {"lxx", "gnt"} or not re.fullmatch(r"G\d+", strong):
        abort(404)
    return jsonify(greek_concordance(corpus, strong))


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


@app.get("/expressao")
def expression_search():
    query = request.args.get("q", "").strip()
    error = None
    results = []
    if query:
        if len(query.split()) < 2:
            error = "Digite ao menos duas palavras hebraicas para buscar uma expressão."
        else:
            results = search_expression(query)
    return render_template("expression.html", query=query, results=results, error=error)


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=True)
