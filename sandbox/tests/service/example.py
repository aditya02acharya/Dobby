from dobby_page import page

sold = [41, 48, 39, 52, 44, 57, 46, 38, 50, 61]  # from the person's file


def work(order: int, cost: float) -> dict:
    def earned(n: int) -> float:
        return sum(2.40 * min(n, each) - cost * n for each in sold) / len(sold)

    gain = earned(order) - earned(60)
    best = max(range(20, 81), key=earned)
    return {"best": best, "gain": round(gain, 2), "size": abs(round(gain, 2)), "more": gain >= 0}


page(
    "order.html",
    """
<aside><p>Two Saturdays were left out, because the shop was closed.</p></aside>
<main><div class="dobby-beside"><div>
<h1>Order <output name="best"></output> croissants for Saturday</h1>
<p>With <output name="order"></output> you earn
<b>€<output name="size" data-places="2" data-why="The mean of ten Saturdays."></output></b>
<span data-when="more">more</span><span data-when="!more">less</span> than with the 60 of today.
That rests on <span data-c="c1">what you sold</span>.</p></div>
<figure class="dobby-stay" data-chart="across" data-x="order" data-y="gain" data-unit="€"
 data-title="Against 60, €" data-up="Better than 60" data-down="Worse than 60">
<label>Ordered <input type="range" name="order" min="20" max="80" step="1" value="48"></label>
</figure>
<label>One costs you €<output name="cost" data-places="2"></output>
<input type="range" name="cost" min="0.5" max="1.5" step="0.1" value="1.1"></label></div></main>""",
    work=work,
    sources={"c1": {"says": "Sold on ten Saturdays", "who": "sales.csv", "read": "31 December"}},
)
