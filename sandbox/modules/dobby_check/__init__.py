"""Reads back what was made, and says what a program would have left out without a word.

    from dobby_check.drawings import check_drawing    # SVG: a browser stops at a broken path
    from dobby_check.scores import check_score        # ABC, MusicXML, MEI: bars that do not add up
    from dobby_check.solids import check_solid        # STL, 3MF, GLB: open, or inside out
    from dobby_check.codes import check_code          # a picture with a QR or shop code in it

Each takes what was made, returns nothing, and raises a ValueError that says what to mend.

`python -m dobby_check.pages page.html` opens a finished page, tries its values and takes pictures.
"""
