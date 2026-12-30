# Design

The interface is called **Proof sheet**. It is drawn from print proofing: a job is a sheet on a viewing table, with the brief in the left margin, the evidence in the right margin and the limits along the bottom edge. It is not a conversation. There are no chat bubbles, avatars, message threads, "thinking" spinners, kanban boards or tiles of statistics.

It was chosen over two other directions after a side-by-side review. Where "Decisions after review" differs from the text above it, the decisions win.

## The idea

**It stays in pencil until a person inks it.** Repro artists sketched in non-photo blue because the camera could not see it: nothing in blue could reach print. Here, whatever the agent supplies without your word (an assumption, a live draft, a note, an unapproved letter) is blue. Whatever you say, confirm or approve is ink.

Three more rules carry the rest:

1. **White is the sheet.** The room is a neutral grey viewing booth. The only white area is the work itself: the paper, the workbook, the letter, the answer, the blank new job. (Popovers borrow it while open.) Selection is a lighter grey, never white.
2. **Red is a failed check.** Not stop, not refuse, not over budget, not deleted text.
3. **A mark must encode state.** If a mark could be removed without losing information, it is removed.

| Mark | Encodes | States |
|---|---|---|
| Crop marks | The exact bounds of what will leave Dobby | Blue: not agreed. Thick ink: a person approved these bytes. None: not a deliverable |
| Registration mark | Two separate questions about a passage | Circle: located in the source. Cross: supports the claim. Centred cross: both. Cross out of register: located but overstated. Dashed cross: not judged. Dashed circle: near match only. Square: a calculation |
| Patch strip | Checks, one patch each, in clause order | Solid passed, red with a cross failed, half blue running, outline not run, hatched could not run, dotted out of date, barred waived |
| Leader line | Which passage a note belongs to | Blue evidence, ink your own mark, red a failed check. Thick for the current one |
| Hatching | Committed but not final | Money held for calls in flight; work held up by a decision |
| Stamp | Outcome from the server | Solid Complete, double-ruled Partial with its gaps listed directly under it, dashed Not finished |

Every mark is paired with words. None relies on colour alone.

## Type

- **Rosario** (Omnibus-Type, OFL, variable 300 to 700): the whole interface. A humanist sans with slightly flared endings and a calligraphic `g`, `y` and `f`, so it has a voice at 40px and stays economical at 14px. It has real tabular lining figures, set globally. It is not in the set of faces every generated interface uses.
- **Faustina** (same foundry, OFL, variable 300 to 800): deliverables and quoted source passages only. If it is in Faustina, it is the work or it is evidence. Sturdy and low in contrast, made for continuous reading; not a display serif.
- **Chivo Mono** (same foundry, OFL, variable), through the token `--code-face`: program code and logs only, because columns carry meaning there. Nowhere else.
- Scale 14, 16, 19, 23, 28, 40. Hierarchy on the desk is type size, not containers. Sentence case throughout. No capitals labels, no centred dots.

The files come from `@fontsource-variable/rosario` and `@fontsource-variable/faustina`, in Latin and extended Latin.

`font:` shorthand resets `font-variant-numeric`, and Rosario then falls back to old-style figures. Restate `lining-nums` wherever the shorthand is used.

A letter names material, in ink, because the person supplied it. A number names a requirement or a citation.

## Colour

Tokens are in `frontend/src/styles/tokens.css`. axe-core reports no violations, contrast included, on any page in either mode at 1440 and 390.

- `--pencil` (#a4dded, the non-photo blue) is only for fills and marks. Words use `--pencil-text`; strokes that must be seen use `--pencil-line`.
- **Light-table mode is not an inversion.** On a light table the film is the darkest thing on the glass and its marks glow. So the sheet is darker than the room, which is the opposite of the usual "raised surfaces are lighter". Ink becomes a cold white.

## Motion

Only a change of state moves, and it moves where it happened. Nothing animates on load.

- 90ms: hover and press.
- 180ms: selection. Notes slide to sit level with their passage and the current leader line is drawn.
- 320ms: pencil becomes ink, on confirm and approve. This is the one gesture with any ceremony.
- The drafting caret blinks. There are no spinners; running work says what it is doing, and a stall says how many steps have found nothing new.
- `prefers-reduced-motion` sets all durations to zero and stops the caret.

## Anatomy

**Clause.** Number, text, origin ("You said", "Dobby assumed", "You confirmed"), patches. A failure is always open; passing checks open on selection. An assumption shows the disputed value underlined in blue, why it matters, and *Confirm* or *Correct it* in place. Selecting a clause turns its number blue here and beside the passages that answer it, tints those passages, opens the first claim and pulls the evidence level.

**Note.** Citation number, source, registration mark, one line of status. Current: locator, exact passage in its context with the matched span marked, then *Located* and *Supports the claim* as two rows. Calculations show the working instead. Notes never overlap: the current one sits level with its claim and the others make room.

**Sheet.** Rendered deliverable with claim underlines, clause numbers in its own margin, your locked wording in ink with a bar, live text in blue, and unwritten sections as plain headings. In the workbook the margin holds the proof of the failed check, level with the cell.

**Limits strip.** Money (spent solid, held hatched), working time and deadline, permitted actions in words, sources rule, then *Instruct*, *Pause*, *Stop*. Dashed underlines are editable in place.

**Limits sentence.** The same limits before a job starts, as prose with blanks. A dashed underline is a default; ink is a limit you changed for this job.

**New job.** A ruled, numbered sheet. Each line is one requirement, Enter makes the next, pasting a list makes several, and `N` focuses it. The lines join with newlines into `JobCreate.request`; the blanks map to `Limits`. Assumptions appear only after triage, so the sheet does not pretend to know them yet.

**Instruction.** Select words in the paper and choose *Mark this passage*, or use *Instruct* for the whole job. *After this step* or *Now, and drop what it is doing*. Then *Received*, then *Applied at step N*. A short ledger, not a thread.

**Approval.** Same three columns: terms, exact content in crop marks, then what changed and what it could give away. The agent's reason is last, in quotation marks and in blue. The scope of the approval is stated beside the button.

**Answer.** One slip of white, two notes, a stamp, a cost. Nothing else of the job view appears.

## Phone (below 960px)

The sheet is the screen. The margins become panels over its lower part, opened from a bar at the thumb: Brief (with the count to confirm), Evidence, money, Instruct. Tapping a claim opens its evidence while the passage stays visible above. Leader lines go. The approval bar is Terms, changes, Decide, so sending takes two deliberate taps. The workbook shrinks to fit rather than scroll, because a clipped figure is a wrong figure. A wider sheet needs snapping by whole column. The desk becomes needs, new job, changed, running, standing, which is also its source order.

## Accessibility

- Landmarks, one `h1` a page, a skip link, native buttons, selects, popovers and tables.
- Claims are focusable and act as buttons, described by their note. Up and Down move between clauses. Left and Right switch tabs. Escape closes panels.
- Focus is a 2px ink outline with a gap, visible in both modes.
- Patch strips read as "Checks: 6 passed, 1 failed, 2 running now, 3 not yet run". Live drafting is not announced; results of your own actions are.
- Phone targets are 44px for main actions. Inline links in prose are smaller.

## Decisions after review

**Marks must not lie**
1. Crop marks go round exactly what will leave Dobby and nothing else. An approval has two views, *Changes since …* and *Exactly as sent*. Crop marks appear only on *Exactly as sent*. Approving switches to it. Approved marks never surround struck-out text.
2. Every column of a view is derived from one server state object. When an action or job changes state, all of it changes. No column is patched by hand.
3. The stamp names the worst thing first: "Not finished: 1 failed, 5 to run", never "6 open".
4. Limits are never dropped by a breakpoint, and *Pause* and *Stop* are always visible, on a phone too.
5. On a phone, the destination, whether it is outside the organisation and the number of changes sit directly above *Approve*.
6. Marks always come with words. A patch strip or registration mark never appears without its label or a sentence beside it.

**Colour**
7. Blue means *supplied by the agent and not confirmed*, and nothing else. That covers a use of material that Dobby guessed: a dashed blank in blue, plain for the default, ink once you chose. Selection is neutral: a tint and an edge. Gateway statements, running checks and inserted text do not use blue.
8. The room is dark enough that the white sheet is unmistakable on a cheap monitor: at least 1.35:1 between sheet and room, plus a hairline.
9. Provenance survives dark mode. Confirmed wording carries a bar and a printed label as well as ink.
10. Removed code is struck through with a "−", never red. Added code has a tint and a "+". Red stays a failed check.

**Trust**
11. The underline of a claim carries its state: solid is located and supported, dashed is not judged yet, dotted is located but only partly supported, wavy red is contradicted, overstated or not found.
12. *What is missing* lists each gap with "Closes when …" and sits above the sheet of an unfinished or partial job. While a job runs, the header can open "If it stopped now: partial, 5 gaps".
13. A failed clause shows the disagreement as a small table: what each file or source says.
14. Several passages under one claim are judged separately, each with "Judged by …, not the writer".
15. A source rule or limit that came from a line of the brief says "Set by line 4".
16. An uncertain delivery is a question: "Did it arrive? It may or may not have gone."

**Acting on the work**
17. Selecting words offers three verbs: *Change this*, *Keep this wording*, *Ask for proof*. *Instruct* docks under the brief and never covers evidence, limits, *Pause* or *Stop*.
18. Questions of fact get equal buttons, so the design never leans towards an answer. The filled button is kept for the one step that moves work forward.
19. A button names its effect and how often: "Send this email once".
20. *Why it has to ask* lists the reasons in words: it read something private, it read something from outside, this would leave the building.

**The desk**
21. Running jobs share one time axis, the **stringline**. Each lane is a job: a solid line while it works, a thick flat line while it learns nothing new, a dotted line while it waits for you, a gap while paused, ticks for milestones, a double line at the deadline. It is drawn from recorded events. It never predicts progress.
22. The desk also shows today's spending against today's cap, and what similar jobs have cost once there is enough history to say.
23. An unanswered assumption that would change the result is pinned to the top of the brief.

**Layout**
24. Notes whose claim has scrolled away collapse into a count. Only the current leader line is drawn, and it starts at the edge of the sheet, never between lines of text.
25. Deliverables that are web pages, PDFs, slides or workbooks are shown in an isolated frame or as rendered pages, with their claims listed in the right margin in page order.
