"""Colours and fonts shared by every exported file.

The fonts are those that Office installs on every computer. The sandbox has replacements with the
same widths, so that lines and pages break in the preview where they break for the recipient.
"""

TEXT_FONT = "Cambria"
HEADING_FONT = "Calibri"
CODE_FONT = "Courier New"

INK = "1C1F24"
QUIET = "5B626D"
RULE = "C9CED6"
FAINT = "F3F5F7"
ACCENT = "0B5C8C"

# In this order, neighbours stay apart for people with colour-blindness, and each has a contrast
# of at least 3:1 against white. Checked by calculation; run the check again after any change.
SERIES = ("0A6EA8", "D96A12", "0A9A86", "8A4FD0", "A98200", "D1457F")
