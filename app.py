import re

from flask import Flask, abort, jsonify, render_template, request, url_for

from bible_data import (
    books,
    chapter_verses,
    chapters,
    greek_concordance,
    get_book,
    gnt_strong_concordance,
    SEARCH_MODES,
    STRONG_SEARCH_RELATIONS,
    hebrew_strong_concordance,
    search_ara,
    search_greek_strong_codes,
    search_greek_text,
    search_reference,
    verse_detail,
)


app = Flask(__name__)
SEARCH_RESULTS_PER_PAGE = 30


def _requested_search_page():
    page_value = request.args.get("page", "1")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", page_value):
        abort(400)
    return int(page_value)


def _paginate_search_results(results, page):
    total_results = len(results)
    total_pages = max(
        1, (total_results + SEARCH_RESULTS_PER_PAGE - 1) // SEARCH_RESULTS_PER_PAGE
    )
    if page > total_pages:
        abort(404)
    start = (page - 1) * SEARCH_RESULTS_PER_PAGE
    page_results = results[start : start + SEARCH_RESULTS_PER_PAGE]
    page_numbers = range(max(1, page - 2), min(total_pages, page + 2) + 1)
    return page_results, total_results, total_pages, page_numbers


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
    mode = request.args.get("mode", "literal")
    if mode not in SEARCH_MODES:
        abort(400)
    page = _requested_search_page()
    partial_match = mode != "literal" and request.args.get("partial") == "1"
    if not query:
        if page != 1:
            abort(404)
        return render_template(
            "search.html", query=query, mode=mode, partial_match=partial_match,
            reference=None, reference_error=False, results=[], total_results=0,
            page=page, total_pages=1, page_numbers=range(1, 2),
        )
    reference = search_reference(query)
    all_results = [] if reference else search_ara(
        query, mode=mode, partial=partial_match
    )
    results, total_results, total_pages, page_numbers = _paginate_search_results(
        all_results, page
    )
    reference_error = bool(re.fullmatch(r".+?\s+\d+\s*:\s*\d+", query)) and reference is None
    return render_template(
        "search.html", query=query, mode=mode, partial_match=partial_match,
        reference=reference, reference_error=reference_error, results=results,
        total_results=total_results, page=page, total_pages=total_pages,
        page_numbers=page_numbers,
    )


@app.get("/buscar-grego")
def search_greek():
    query = request.args.get("q", "").strip()
    mode = request.args.get("mode", "literal")
    if mode not in SEARCH_MODES:
        abort(400)
    page = _requested_search_page()
    partial_match = mode != "literal" and request.args.get("partial") == "1"
    strong_search = request.args.get("strong") == "1"
    strong_relation = request.args.get("strong_relation", "same_verse")
    if strong_relation not in STRONG_SEARCH_RELATIONS:
        abort(400)

    all_results = []
    strong_error = None
    strong_codes = ()
    if query:
        if strong_search:
            try:
                all_results, strong_codes = search_greek_strong_codes(
                    query, relation=strong_relation
                )
            except ValueError as error:
                strong_error = str(error)
        else:
            all_results = search_greek_text(
                query, mode=mode, partial=partial_match
            )

    results, total_results, total_pages, page_numbers = _paginate_search_results(
        all_results, page
    )
    return render_template(
        "greek_search.html",
        query=query,
        mode=mode,
        partial_match=partial_match,
        strong_search=strong_search,
        strong_relation=strong_relation,
        strong_codes=strong_codes,
        strong_error=strong_error,
        results=results,
        total_results=total_results,
        page=page,
        total_pages=total_pages,
        page_numbers=page_numbers,
    )


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


@app.errorhandler(OverflowError)
def overflow_error(_error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run()
