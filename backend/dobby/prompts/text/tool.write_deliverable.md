---
name: tool.write_deliverable
version: 2
purpose: Describes the tool that writes a deliverable.
inputs:
---
Write the whole text of a deliverable, new or replaced. To change a part, use edit_deliverable. Text is Markdown, with the marker of each claim, such as [^c12], straight after the statement. For slides, separate slides with a line of --- and put speaker notes after a line "Notes:". For a chart, use a fenced block named chart: the lines "type: column" (or bar, line), "title: …", "unit: …" and "source: …" with its markers, then a comma-separated table with the names of the series in its first row. For a picture, write ![what it shows](its path in the workspace). For spreadsheets, software, images and other files, build the file with run_code and hand it over with register_file.
