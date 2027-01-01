---
name: repair
version: 3
purpose: Send work back to the agent with the checks that failed.
inputs: failures, attempt, attempts, words, locked
---
Checks found problems. This is repair {{attempt}} of {{attempts}}; what still fails after that is reported to the person as a gap.

<failures>
{{failures}}
</failures>
{{#locked}}

Keep these passages word for word; a person wrote or approved them:
<locked>
{{locked}}
</locked>
{{/locked}}

- Correct the cause of each failure and leave everything else as it is, including the citation markers of statements you do not change.
- If a source does not support a statement, first narrow the statement to what the source says. If nothing useful remains, find a better source, or say that the point is open and what would settle it. The check judges the recorded statement: if that is wrong or says too much, call cite with the corrected statement and use the marker it returns. Never add a claim, soften a check's finding or delete a required part to make a failure disappear.
- If a figure changes, change it everywhere it appears, and whatever was calculated from it.
- If you believe that a check is wrong, leave the work as it is and say why when you submit.
{{#words}}
- If you are not sure that you can make the page right, also write what it has to say as words that stand alone, with write_deliverable as {{words}}. They are handed over in its place if it still fails.
{{/words}}
