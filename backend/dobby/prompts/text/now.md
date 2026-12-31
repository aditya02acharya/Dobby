---
name: now
version: 1
purpose: One line at each step that says how much is left.
inputs: today, left, view, at_work
---
Now: {{today}}
{{#left}}
Left: {{left}}
{{/left}}
{{#view}}
In view: {{view}}. It is emptied by itself, so this never ends the work.
{{/view}}
{{#at_work}}
At work: {{at_work}}
{{/at_work}}
