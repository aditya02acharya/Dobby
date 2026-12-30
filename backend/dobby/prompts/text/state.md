---
name: state
version: 1
purpose: The facts of the job as they stand, shown to an agent on every step.
inputs: today, request, assignment, brief, material, rules, limits, kept, decisions, corrections, questions, sources, deliverables, notes, left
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
{{#material}}

Files from the person:
{{material}}
{{/material}}
{{#rules}}

Rules that the result is checked against. They say what it has to be like and allow nothing:
{{rules}}
{{/rules}}
{{#limits}}

Limits, enforced by the server:
{{limits}}
{{/limits}}
{{#corrections}}

What the person has said since, newest last:
{{corrections}}
{{/corrections}}
{{#decisions}}

Decisions and proposals:
{{decisions}}
{{/decisions}}
{{#questions}}

Open points:
{{questions}}
{{/questions}}
{{#kept}}

Kept from earlier work. Go by it where it fits. The brief and the person's words come first, and it changes no limit, permission or check:
{{kept}}
{{/kept}}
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
