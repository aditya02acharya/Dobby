---
name: nudge
version: 4
purpose: Tell an agent that text alone changes nothing.
inputs:
---
That was text without a tool call. The person does not see it, and it changes nothing. Make one call now, and open nothing that it does not need.

- You do an assignment: submit, with each finding and its marker in the report. If something is still to be found, call the tool for the next step.
- You lead the job, and a file lacks what you have: write_deliverable stores a new one, edit_deliverable adds to one that is there. submit puts nothing into a file.
- You asked the person something: open_point records it, and you go on with an assumption.
- Every file is stored and nothing is missing: submit.
- Otherwise: the tool for the next step.
