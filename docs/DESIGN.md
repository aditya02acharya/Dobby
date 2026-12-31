# Design

The interface is called **Proof sheet**. It is drawn from print proofing: a job is a sheet on a viewing table, with the brief in the left margin, why it is so in the right margin and the limits along the bottom edge. It is not a conversation. There are no chat bubbles, avatars, message threads, "thinking" spinners, kanban boards or tiles of statistics.

It was chosen over two other directions after a side-by-side review. Where "Decisions after review" differs from the text above it, the decisions win.

## The idea

**It stays in pencil until a person inks it.** Repro artists sketched in non-photo blue because the camera could not see it: nothing in blue could reach print. Here, whatever Dobby supplies without your word (an assumption, a live draft, an unapproved letter) is blue. Whatever you say, correct or say yes to is ink.

Four more rules carry the rest:

1. **White is the sheet.** The room is a neutral grey viewing booth. The only white area is the work itself: the paper, the workbook, the letter, the answer, the blank new job. (Popovers borrow it while open.) Selection is a lighter grey, never white.
2. **Red is a failed check.** Not stop, not refuse, not over budget, not deleted text.
3. **A mark must encode state, order, or what belongs to what.** If a mark could be removed without losing information, it is removed.
4. **Everything on a page has a purpose and a place.** Show what somebody must decide or could act on now. Say the unusual. Everything else is one step away, in one place. That a fact is known is no reason to show it.

**Before anything is added to a page, answer in one sentence each: who needs it, at which moment, to do what?** Without an answer it goes into *Why*, *Details*, the stamp or *How it went*, or nowhere. The person who adds something looks first for what it replaces.

**Silence means fine, and only where code knows that it is fine.** Not met, could not look, could not check, not judged, partly supported, contradicted, assumed, sent, not read, nothing new and stopped always speak, on every width, without a click.

**A job has four places:** the brief on the left (what was agreed), the work in the middle with at most one decision above it, *Why* on the right (what you asked about), the limits at the foot. A new feature goes into one of them. *Why* has four rows, By, Rests on, Checked, If wrong. They are made from records, never by a model.

| Mark | Encodes | States |
|---|---|---|
| Crop marks | The exact bounds of what will leave Dobby | Blue: not agreed. Thick ink: a person approved these bytes. None: not a deliverable |
| Patch strip | Checks, one patch each, in clause order. Only in the opened stamp and, as one red patch, on the tab of a file with a failed check. Single patches also stand in *How it went*, each beside its words | Solid passed, red with a cross failed, half blue running, outline not run, hatched could not run, dotted out of date, barred waived |
| Stamp | Outcome from the server | Solid Complete, double-ruled Partial, dashed Not finished and Waiting for you |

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
- 180ms: selection.
- 320ms: pencil becomes ink, on a yes, a correction and approve. This is the one gesture with any ceremony.
- The drafting caret blinks. There are no spinners; running work says what it is doing, and a stall says how many steps have found nothing new.
- `prefers-reduced-motion` sets all durations to zero and stops the caret.

## Anatomy

**Clause.** Number, text, and a mark only for what is unusual: "Dobby assumed", "Read from your words" for a line from a later instruction, "Changed by what you said" for a line that an answer or an instruction speaks about, "From your preferences" with whose they are, "Not met", "Could not be checked". Selected: *Correct it*, *Take it out*, *That is right* where Dobby assumed, and *Keep for other jobs*, quietly, on a line that is the person's. One that was kept has *Not here* and *Change it* instead. Selecting a clause turns its number blue here and beside the passages that answer it, tints those passages, and says in *Why* what the line rests on.

**Later words.** A selected line shows what was said about it since, with *Reword the line* (the suggestion stands in the field already), *It does not concern this line* and *Withdraw it*. Once the job has ended, *Reword the line* goes into the next round, and a line whose check no longer counts has *Check it again*.

**Kept for later jobs.** Under Setup, one list: what is offered for everybody, yours, everybody's. A sentence says which work it is for, where it came from and that no job uses it only where that is unusual. The result of a trial stands beside the decision of an owner as counts, and never as a promise. Its earlier wording stands in *Change*. What Dobby suggests is shown once on the finished job, below the work, with *Keep it* and *No*, and never on the desk. How well jobs went and what the models are told are reached from *Models*.

**Why.** Whatever you select, a statement, a line, an assumption, a gap, a sent email, a limit or a moment in the record, has the same four rows. **By**: who or what, and when. **Rests on**: the exact passage, words or cells; a guess below it stays blue. **Checked**: what was checked, by whom and with what result, or "No". **If wrong**: what would change, left out when nobody recorded it. Under them stands what you can do, and then the few other things that speak. The name of a source opens it at the passage. Up to 1240px the column comes only when something is selected; the trouble with a statement stands under its paragraph, and is not said again in the column.

**Result.** Above the sheet of a finished job stands what is particular to this result and could change what the person does with it. Whoever adds a sentence there asks two things. *Is it true of every result of this kind, or of everything these models do?* Then it goes behind *Not tried*, one quiet word beside *How it went*: nobody has tried it, not opened in Safari, judged only by the model that wrote it. *Would a person be angry to find it out later?* Then it speaks at once: what is missing, what was sent, contradicted sources, pages that nobody read, also of a contract or a workbook that was only changed by a program, a repair that was never run.

- The headline of a complete result is its answer. That of a partial one says the heaviest thing that is missing, in one sentence, and how many more are open. The model's own sentence never stands above gaps.
- A gap is what is wrong and what can be done about it, one short sentence each, heaviest first. The verbs of the second sentence are the buttons. Three are in view and the rest behind "4 more", which never holds a single one. How a check found it stands in *Why*.
- An assumption stands once: in its line of the brief. It stands above the result where no line holds it in the same words, and on a phone, where the brief is out of sight, if it changes more than a detail.
- The cause of a repaired fault is said as the cause. What Dobby says of other work begins "Dobby says", because nobody held it against the work.

**Rounds.** *Go on with this job* starts the next round, with its own money, time and models in one sentence of blanks. Earlier rounds are one line each at the end of the brief, five in view. An opened one is the same page as it was then, with nothing to change on it, and *Back to now* always in sight. *Go back to this* starts the next round from it. While a round works, the head leads to the result before it, and *Stop* offers to keep that. The words are "round" and "assistant", and never context, token, strand or thread.

**Assistants.** Those at work stand at the top of *Why*: what each was asked, what it does now, *Correct* and *Stop*. Where *Why* is not in sight, the head counts them and opens it. An instruction that names one offers "Only to Birch", and the ledger says whether Birch read it or had already reported.

**What was said.** Above 40% of what the model can read, the instructions that take most room are listed with *Withdraw* and *The brief covers this*. Below that nothing is said about it.

**Sheet.** Rendered deliverable with claim underlines, clause numbers in its own margin (lines that rest on one passage share a mark, "1–4"), your locked wording in ink with a bar, live text in blue, and unwritten sections as plain headings. A failed cell of a workbook is marked where it stands. *Version* holds everything about versions: earlier ones, what changed, *Edit the text*, *Go on from this in a new job*.

**Choice.** When somebody has to choose, *The choice* is a tab beside the files, on one sheet: what comes first and why, in sentences, what would change it, what counts, and one row for each option. *What counts for you* is prose with blanks. A blank is ink where the person's words said it or somebody set it, blue where Dobby assumed it, and a change counts at once. A value opens its source in *Why*; one that Dobby judged is blue, and its reason stands under the table. There are no points or scores, because nobody can act on them. When the text recommends another option than the one that comes first now, the sheet says so and offers *Bring the text in line*. People are set out and never ranked.

**Code.** Numbered lines on the sheet, with a field to find something. A repaired file opens at *What changed*, which folds what is the same. In a document or a deck somebody handed over, it shows only the passages that changed, each under its heading or slide. A project has its files beside the code, those that run by themselves are named.

**Page.** Runs on the sheet in a frame of its own. *Point at something* takes the next tap and puts what was meant into *Go on with this job*; several places become a numbered list, from which each can be left out. A new version waits until somebody asks for it with *Show the new version*, because it begins the page anew. On a phone a page opens in the full window, and one that is closed there is always the newest.

**How it went.** The stamp stands beside the heading, so nobody scrolls for the result, and the line ends with when, how long after it began and what is missing. The versions of the work in order, down the middle, each shown as what it is: its first lines, the words that changed, the corner of a sheet, the picture of a page. On the left what went into it, on the right what the checks found, for which file, what could not be checked, by name, and *Not checked* where no check ran. The line breaks where the job waited or was paused, and says where it got stuck. What did not come about has a dashed edge. A question stands above what was answered or assumed. At first sight there are at most five rounds, and an earlier one is told as one step. The newest is told in full up to five steps; a longer one is its beginning, its end and what lies between as one. Of a long list four are in view, with what people said, what is still asked and what was read before the rest. Assistants are a number, with names only for those at work and those that gave up. Whatever is left out is one press away. Everything can be pressed for the four rows of *Why* and leads to the version as it was; the whole record is at the end. The length of the line says nothing, and nothing says why unless the record does. An answer in one go is a sentence.

**Limits strip.** Money, working time and deadline in words, *Pause*, *Stop*, *All limits*. Permissions and the source rule only when they differ from the usual. Dashed underlines are editable in place.

**Limits sentence.** "Heron Large does the work, for up to $12.00 and 3 hours. *Change*". *Change* opens the same limits as prose with blanks. A dashed underline is a default; ink is a limit you changed for this job.

**New job.** A ruled, numbered sheet that starts with one line. Each line is one requirement, Enter makes the next, pasting a list makes several, and `N` focuses it. The lines join with newlines into `JobCreate.request`; the blanks map to `Limits`. Assumptions appear only after triage, so the sheet does not pretend to know them yet.

**Material.** One row for each thing that is handed over: letter, name, what it is for, *Remove*. A second line only for what somebody has to know, in bold: what was not read, what is hidden. The name opens what Dobby found in it, and lets a person show hidden values to the models. A long text, code or a table that is pasted becomes such a row in every field for words, byte for byte, and the sentences beside it stay words.

**Instruction.** Select words in the paper and choose *Change this*, or use *Tell Dobby* for the whole job. *After this step* or *Now, and drop what it is doing*. Then "Taken into account, 09:53". A short ledger, not a thread, and never an answer.

**Approval.** Same three columns: terms, exact content in crop marks, then what changed and what it could give away. The agent's reason is last, in quotation marks and in blue. The scope of the approval is stated beside the button.

**Answer.** One slip of white with *Why* beside it, when it was and what it cost in one line, and the field to go on, with earlier rounds under it. The stamp appears only when the answer is not complete.

## Phone (below 960px)

The sheet is the screen. The margins become panels over its lower part, opened from a bar at the thumb: *Brief*, *Why* (with "1 to look at" only when something speaks), the amount spent, *Tell Dobby*. Tapping a claim opens *Why* while the passage stays visible above. The approval bar is Terms, changes, Decide, so sending takes two deliberate taps. The workbook shrinks to fit rather than scroll, because a clipped figure is a wrong figure. A wider sheet needs snapping by whole column. The desk becomes needs, new job, under way, finished, which is also its source order.

## Accessibility

- Landmarks, one `h1` a page, a skip link, native buttons, selects, popovers and tables.
- Claims are focusable and act as buttons, described by what *Why* says of them. Up and Down move between clauses. Left and Right switch tabs. Escape closes panels.
- Focus is a 2px ink outline with a gap, visible in both modes.
- Live drafting is not announced; results of your own actions are.
- Phone targets are 44px for main actions. Inline links in prose are smaller.

## Decisions after review

**Marks must not lie**
1. Crop marks go round exactly what will leave Dobby and nothing else. An approval has two views, *Changes since …* and *Exactly as sent*. Crop marks appear only on *Exactly as sent*. Approving switches to it. Approved marks never surround struck-out text.
2. Every column of a view is derived from one server state object. When an action or job changes state, all of it changes. No column is patched by hand.
3. The stamp says one thing: *Not finished*, *Waiting for you*, *Complete*, *Partial*, *Blocked* or *Stopped*. It always opens, first on what would close each gap, then on every check with who judged it.
4. Money, time, *Pause* and *Stop* are visible at every width. Permissions and sources are named at the foot only when they differ from the usual, with the line that set them.
5. On a phone, the destination, whether it is outside the organisation and the number of changes sit directly above *Approve*.
6. Marks always come with words. A patch strip never appears without its label or a sentence beside it.

**Colour**
7. Blue means *supplied by Dobby and not confirmed*, and nothing else. That covers a use of material that Dobby guessed: a dashed blank in blue, plain for the default, ink once you chose. Ink comes from a person's words, a correction or a yes, never from an approval of something that contains it. Nobody is asked to confirm for its own sake, and nothing counts what is unconfirmed. Selection is neutral: a tint and an edge. Gateway statements, running checks and inserted text do not use blue.
8. The room is dark enough that the white sheet is unmistakable on a cheap monitor: at least 1.35:1 between sheet and room, plus a hairline.
9. Fixed wording has a bar and the word "Yours", in both modes. Which person fixed it, and when, is in *Why*.
10. Removed code is struck through with a "−", never red. Added code has a tint and a "+". Red stays a failed check.

**Trust**
11. The underline of a claim carries its state. Located and supported: one thin line in `--text-2`. Not judged: dashed. Partly supported: dotted. Contradicted, overstated or not found: wavy red. All but the first are also said in words, in *Why* or under the paragraph.
12. The gaps stand above the sheet of an unfinished or partial job, as **Result** says. While a job runs, the stamp holds them.
13. A failed line or a disagreement opens in *Why*, with what each file or source says.
14. Several passages under one claim are judged separately. Who judged stands in *Why*. Where the writer's own model is the only proof, *Not tried* says so.
15. A source rule or limit that came from a line of the brief says "Set by line 4".
16. An uncertain delivery is a question: "Did it arrive? It may or may not have gone."

**Acting on the work**
17. Selecting words offers three verbs: *Change this*, *Keep this wording*, *Ask for proof*. *Tell Dobby* docks under the brief and never covers evidence, limits, *Pause* or *Stop*.
18. Questions of fact get equal buttons, so the design never leans towards an answer. The filled button is kept for the one step that moves work forward.
19. A button names its effect and how often: "Send this email once".
20. *Why it has to ask* lists the reasons in words: it read something private, it read something from outside, this would leave the building.

**The desk**
21. Jobs under way are a list of titles with what they do. "Nothing new since 10:21" is said in words. No time line and no progress.
22. Spending is on the desk from 80% of the day's limit. What similar jobs cost stands beside the amount while it is changed.
23. An open question that would change the result stands above the work, one at a time.

**Layout**
24. The margin shows only claims that speak, and what is selected. The leader line starts at the edge of the sheet, never between lines of text.
25. Deliverables that are web pages, PDFs, slides or workbooks are shown in an isolated frame or as rendered pages, with their claims listed in the right margin in page order.
