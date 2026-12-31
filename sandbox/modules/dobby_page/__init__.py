"""Writes a page that reacts, from Python. Everything it can show is worked out beforehand.

    from dobby_page import page

    def work(order: int) -> dict:
        return {"gain": round(2.4 * min(order, 47) - 1.1 * order)}

    page("order.html", '''<main><h1>You earn €<output name="gain"></output></h1>
    <label>Ordered <input type="range" name="order" min="20" max="80" step="1" value="48"></label>
    </main>''', work=work, records={"sold": sold}, sources={"c1": {"says": "…", "who": "…"}})

`body` is ordinary HTML with the attributes of the shelf. `work` is called once for every
combination of values that the fields in it can have, by their names, and returns what the outputs
show. What cannot be listed, such as free text, needs a page with its own `calc`.
"""

from .writing import page

__all__ = ["page"]
