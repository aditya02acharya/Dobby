---
name: cut_off
version: 2
purpose: Tell an agent that its last answer was too long to arrive whole.
inputs:
---
Your last answer reached the output limit and was cut off. Work in smaller parts. A long text for the reader: store its first part with write_deliverable, then add each following part with edit_deliverable, by replacing the last sentence with that sentence and the next part. A report in submit: only the findings, each on one line with its marker.
