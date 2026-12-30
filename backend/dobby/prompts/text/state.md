---
name: state
version: 1
purpose: The facts of the job as they stand, shown to an agent on every step.
inputs: today, request, assignment, brief, limits, advice, decisions, corrections, questions, sources, deliverables, notes, left
---
{{#today}}
Now: {{today}}
{{/today}}
{{#request}}

<request>
{{request}}
</request>
{{/request}}
{{#assignment}}

Your assignment:
<assignment>
{{assignment}}
</assignment>
{{/assignment}}
{{#brief}}

Brief:
{{brief}}
{{/brief}}
{{#limits}}

Limits, enforced by the server:
{{limits}}
{{/limits}}
{{#corrections}}

What the person has said since, newest last:
{{corrections}}
{{/corrections}}
{{#decisions}}

Decided:
{{decisions}}
{{/decisions}}
{{#questions}}

Questions to the person:
{{questions}}
{{/questions}}
{{#advice}}

{{advice}}
{{/advice}}
{{#sources}}

Sources opened:
{{sources}}
{{/sources}}
{{#deliverables}}

Deliverables:
{{deliverables}}
{{/deliverables}}
{{#notes}}

Your notes:
{{notes}}
{{/notes}}
{{#left}}

Left: {{left}}
{{/left}}
