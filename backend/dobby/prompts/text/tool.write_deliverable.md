---
name: tool.write_deliverable
version: 3
purpose: Describes the tool that writes a deliverable.
inputs:
---
Write the whole text of a deliverable, new or replaced; edit_deliverable changes a part. Text is Markdown, with the marker of each claim, such as [^c12], straight after the statement. Slides: a line of --- between them, speaker notes after a line "Notes:". Chart: a fenced block named chart with the lines "type: column" (or bar, line), "title: …", "unit: …" and "source: …" with its markers, then a comma-separated table whose first row names the series. Picture: ![what it shows](its path in the workspace). Spreadsheets, software, images and other files are built with run_code and handed over with register_file.
