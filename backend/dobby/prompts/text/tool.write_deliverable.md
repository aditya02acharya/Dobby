---
name: tool.write_deliverable
version: 4
purpose: Describes the tool that writes a deliverable.
inputs:
---
Write a whole deliverable, new or replaced; edit_deliverable changes a part. Text is Markdown; Dobby makes Word, PDF or PowerPoint in the look given. Markers such as [^c12] go straight after the statement. Slides: a line of --- between them, speaker notes after a line "Notes:". Chart: a fenced block named chart with the lines "type: column" (or bar, line), "title: …", "unit: …" and "source: …" with its markers, then a comma-separated table whose first row names the series. Picture: ![caption](its workspace path). Spreadsheets, software, images, changed Office files: run_code, then register_file.
