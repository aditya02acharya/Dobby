---
name: stall
version: 2
purpose: Tell an agent that its last steps brought nothing new, and what to do about it.
inputs: pattern, tried, must_change
---
Your last steps produced no new source, claim, file or passed check: {{pattern}}
{{#tried}}
Already tried:
{{tried}}
{{/tried}}
{{#must_change}}
This is the second notice. Do not call the same tool for the same purpose again. Choose one of these now:
- another kind of source: the original publisher, a data file, a file the person supplied;
- another way: calculate it, or derive it from what you have, and record how;
- narrow or drop the statement you cannot support, and name it as open in the deliverable;
- record it with open_point, if only the person can know;
- submit what is supported.
{{/must_change}}
Work out why these steps could not succeed. Then take a step that would give new information, or go on with another part of the brief. If the information is not available to you, say so in the deliverable, with what would settle it.
