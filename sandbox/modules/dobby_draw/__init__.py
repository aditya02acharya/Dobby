"""Finishes a picture that is written as SVG: words that fit, files, and what to mend in it.

from dobby_draw import Box, Picture, animate

picture = Picture("a4", "#0e2a3b")
picture.add('<circle cx="500" cy="900" r="300" fill="#f2b46c"/>')
picture.text("Moon over Bern", Box(80, 60, 840, 200), "Lato:bold", "#ffffff")
picture.save("moon.png", "moon.pdf")
"""

from .animation import animate
from .box import Box
from .picture import SIZES, Picture

__all__ = ["SIZES", "Box", "Picture", "animate"]
