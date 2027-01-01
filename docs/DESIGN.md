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

**Before anything is added to a page, answer in one sentence each: who needs it, at which moment, to do what?** Without an answer it goes into *Why*, *Details* or *How it went*, or nowhere. The person who adds something looks first for what it replaces.

**Silence means fine, and only where code knows that it is fine.** The one exception is what somebody asked for: a line of it that is met says so, because that is what they come to see. What is not met, not looked up, not checked, not judged, partly supported, contradicted, assumed, sent or not read always speaks once a job rests: as a question, as something Dobby still has to do, or as a place to look at. Nothing new and stopped speak at once. On a phone the places to look at are one tap away, and the bar counts them.

**A job has four places:** *What you asked for* on the left (each line of it, and how it stands), the work in the middle with at most one decision above it, *Why* on the right (what you asked about), the limits at the foot. A new feature goes into one of them. *Why* has four rows, By, Rests on, Checked, If wrong. They are made from records, never by a model.

| Mark | Encodes | States |
|---|---|---|
| Crop marks | The exact bounds of what will leave Dobby | Blue: not agreed. Thick ink: a person approved these bytes. None: not a deliverable |
| Mark of a line | How one line of what was asked for stands | Black with a tick: met. Red with a cross: not met. Half black: somebody is at it, or it is being checked. A small page: written, and this version is not checked yet. Dashed and empty: still to come. Ink with a question mark: a question about it is open. A stroke without a box: it needs no check |
| Patch | One check, always beside its words: in *How it went* and in the list of every check | Solid passed, red with a cross failed, half blue running, outline not run, hatched could not run, dotted out of date, barred waived |
| Stamp | That a job rests, and how it came out | Solid Complete, double-ruled Partial, a bar at the left Blocked, plain Stopped, dashed Waiting and Paused |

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

**Where it stands.** One list says what was asked for and how far it is: *What you asked for*, or *What was asked for* when it was somebody else. Above it stands the sum of its marks with a word for each, *1 not met, 4 being checked, 6 met*, which is also the only key to them. The two always agree, because both come from `views/job/brief/standing.ts`. A line gets the mark of the worst thing about it, and is never marked by a guess: that an assistant is at work on a line is a record, that the lead is at it is not, and an assistant that still waits for its turn is on nothing. Only a job that runs is checking anything. Where no file was promised, what is to be sent is the work. What is not met stands first, because in a long list nobody would find it; the others keep their order, and all their numbers. What held before the last change is *not checked yet* like the rest, and the line under the title says that there was a change: a mark of its own was taken for a tick. A line that nothing in the work has to show counts as *needs no check*, and a limit says *The limits of this job see to it*. Below the lines stand words that Dobby has not read yet, counted as still to come, with who added them and when it reads them, and *Take it back*. Then, under *Not right yet*, checks of its own that failed.

**The line under the title** of a job that has not ended says how it stands, and then whether anybody is needed: "The draft is being checked now. After that Dobby tries to repair what is not met. Nothing for you to do." A repair may not succeed, so no more than that is promised. In a later round it says that Dobby is working on a new version and that you see the one before it, and counts neither rounds nor versions. A paused job stays paused after an answer, so it says how many questions it has: "Answer it, then press Go on." Until then *Go on* is not the filled button. It ends in *Nothing for you to do.* only while Dobby goes on by itself, and beside a red mark it says who puts that right. What waits for a yes says itself, here and where the yes is given, that it goes out as it stands, before any check, or which attached file is not checked, failed a check or is not the newest version, so the line leaves that out. The desk, where nobody can say yes to it, leaves it out too. A job that waits says in bold how many things need you, or for whom it waits when it is not you. One that is stuck or without a model for half an hour that you can help. On its right stands what Dobby does at this second, only where no draft and no assistant shows it, and once the job rests, the stamp. *Go on* stands beside *Paused* and nowhere else.

**Clause.** Mark, number, text, and under it only what the mark cannot say: what is wrong, that an assistant is on it, without its name, which would read as a thing, "You changed this. It is not in the work yet.", "Not met before the last change", why it could not be checked and that Dobby tries it again, "Dobby assumed this", "From your preferences" with whose they are, and once the job has ended whose turn it is: "Waits for you" and "Changes as you decided" in ink, "Dobby still has to", "As you decided". A closed line shows four rows, a selected one everything. Selected: *Correct it*, *Take it out*, *That is right* where Dobby assumed, and *Keep for other jobs*, quietly, on a line that is the person's. One that was kept has *Not here* and *Change it* instead. Selecting a clause turns its number blue here and beside the passages that answer it, tints those passages, and says in *Why* what the line rests on.

**Later words.** A selected line shows what was said about it since, with *Reword the line* (the suggestion stands in the field already), *It does not concern this line* and *Take it back*. Once the job has ended, *Reword the line* goes into the next round, and a line whose check no longer counts has *Check it again*.

**Kept for later jobs.** Under Setup, one list: what is offered for everybody, yours, everybody's. A sentence says which work it is for, where it came from and that no job uses it only where that is unusual. The result of a trial stands beside the decision of an owner as counts, and never as a promise. Its earlier wording stands in *Change*. What Dobby suggests is shown once on the finished job, below the work, with *Keep it* and *No*, and never on the desk. How well jobs went and what the models are told are reached from *Models*.

**Why.** Whatever you select, a statement, a line, an assumption, a gap, a sent email, a limit or a moment in the record, has the same four rows. **By**: who or what, and when. **Rests on**: the exact passage, words or cells; a guess below it stays blue. **Checked**: what was checked, by whom and with what result, or "No". **If wrong**: what would change, left out when nobody recorded it. A conclusion or a figure shows above them what it could fall with, on one line with an arm to each: first what is in doubt, last, in blue, what Dobby assumed. Five are in view, and pressing one selects it. *Rests on* then keeps only what is not told there, and goes when nothing is left. Under them stands what you can do, and then the few other things that speak. The name of a source opens it at the passage. Up to 1240px the column comes only when something is selected; what is wrong with a statement stands under its paragraph, and is not said again in the column. When nothing is selected it shows what **Result** says, and nothing where there is nothing to look at.

**Sources.** What a job has read stands by what it does for the work: where sources disagree, each with its value and how it was settled, unless a question or a list on the page tells it already; then what the statements rest on, with how many, those first that do not show all that is said; and last, closed, what was also read. Where no statement stands in the work, and in an earlier round, it is one plain list, because nobody can say what was used.

**Result.** Once a job has ended, the page answers four questions in this order: can I use it, what do I have to decide, where do I have to look, what happens next.

- **The line under the title** is made of parts from records, each there only when it says something: *Dobby can fix:* with the names of up to two places that are wrong, and *2 more* that opens the whole list (*Not checked yet:* where nothing is wrong, *There is no result.* where nothing was made), what was sent, *Two things need you.* (*2 questions are not decided.* for somebody who may not) or *No open questions.* (*Nothing needs you.* where the agent said something with the result, which can name what it left open), and in blue what came of it where the work cannot say it itself. The stamp stays the only word for complete and partial. When it ended, what it cost, *How it went*, *Not tried* and every check with who judged it are in *Details*.
- **One question above the work**, as somebody would ask it, with a sentence on what to look for and up to four answers. An answer says what it does. What Dobby advises comes first, with its reason in blue; a question of fact has no advice, and only its own answers. *Next* passes a question without answering. The words it is about are lit in the work, *Show where* goes there where the sheet can mark them, else the place is told in words, and pointing at an answer shows in blue what it would make of them. What is decided is ink. Nothing in the work changes before *Go on*. When somebody else was faster, the refusal stays while the page goes to the next question. Words that have not arrived are kept.
- **Then what Dobby still has to do**, as one list for everything that needs another round, whatever the reason: what was decided in ink, what is wrong in black, five in view. Each entry has *Show where* and *Leave it*, which takes a fault as it is, without a reason to type. *Go on* is the one filled button, with what it can cost beside it. Where going on is itself the question, the list has no button.
- **On the right, what to compare**: the passages word for word, with the words that decide lit. Below them, or alone when nothing is asked, the places worth a look, each a jump away. The column is called **Look at** whenever there is something to look at, and **Why** when something is chosen. What is wrong is in Dobby's list and at its place, and here only when its place cannot be marked: a name without a word on it tells nobody anything. With nothing to show, the column has no heading and a phone no button for it. A note stands at the place itself and is not said again. Last and closed, *3 smaller things, nothing to do*, each with the finding as the check wrote it.
- **Nothing is said twice**, and nothing that a model wrote stands inside a sentence of the page. It has a direction and a language of its own.
- A job that ended before there were digests has the same places, filled by plain rules from its record of gaps.

While a job works, what it needs stands above the work, drawn the same way and one thing at a time, and *Or first* names the one that can be decided before it: a question, a yes, more money or time, another model, or what else to try when it is stuck. What Dobby assumes meanwhile is the first of the answers, and *That is right* where it is the only one. One that it cannot finish without says so, and one that waits for a yes says, here and where it is decided, when it is sent before anything was checked, or names the attached files that are not checked as they are. The reason that an agent gives for it stands only on the page of the approval, in quotation marks. An earlier round shows what was asked and answered then, without buttons. A stopped job asks nothing.

**Rounds.** *Go on with this job* starts the next round, with its own money, time and models in one sentence of blanks. Earlier rounds are one line each at the end of the brief, five in view. An opened one is the same page as it was then, with nothing to change on it, and *Back to now* always in sight. *Go back to this* starts the next round from it. While a round works, the head leads to the result before it, and *Stop* offers to keep that. The words are "round" and "assistant", and never context, token, strand or thread.

**Found so far.** The thinking that somebody can correct: what is reached, in blue, who is at work on which lines, and what was found, each with its source and each to be opened. While there is nothing to see it stands in the place of the work. Afterwards it moves to the right column and is only what the work does not use yet.

**Assistants.** Those at work stand there with what each does now and its last two findings. The name of one opens *Tell it something* and *Stop it*. One that has ended shows its report in blue. An instruction that names one offers "Only to Birch", and the ledger says whether Birch read it or had already reported.

**What was said.** Above 40% of what the model can read, the instructions that take most room are listed with *Take it back* and *The brief covers this*. Below that nothing is said about it.

**Files.** One tab for each, with *being made* or, once another one is there, *not begun* beside the name of one that has no version, *being made* where the next one is on its way, and *draft* beside any other until the job has ended. The name of one with something wrong in it has the wavy red line that the wrong words have in the work. A file that is another form of one beside it, such as a picture as SVG, shares its tab and stands under *Download*. What somebody does with a file first is a button, unless it is to be read here: *Download* for another program, *PDF to print* or, on a page, *Print* for paper. Every other form is under *Other formats*, except one that was left behind by a change. What the newest version cannot say about itself, such as how to import it, is one line above it, in blue. Two long names share the line, and where names do not fit, *All 9 files* lists them. In a set of files, those that the open question is about come first.

**Sheet.** Rendered deliverable with the numbers of its claims, the number of the chosen line of the brief in its own margin, your locked wording in ink with a bar, and live text in blue. Only prose is shown while it is written: the source of a page, a picture, slides or a program is nothing to look at. There is no sheet before there is something on it. Words that somebody corrected are tinted, with what was said beside them and that this text is from before, until the next version is there. While the job works, the words that a check quoted have the wavy red line, with "Line 1 is not met." under them; why stands beside the line. A failed cell of a workbook is marked where it stands, and no other cell is chosen before somebody presses one. A picture is shown as the picture, also one that is drawn in words such as an SVG, with *Show the code* one press away. Text for another program, such as a calendar, stands line by line as it is. A CSV file stands in cells, like a workbook. Words to send have a line round them and one *Copy*, which takes just them. While the right column has nothing to show, the work has its room, and the left edge of the work stays where it is. *Version* holds everything about versions: earlier ones, what changed, *Edit the text*, *Go on from this in a new job*.

**Choice.** When somebody has to choose, *Comparison* is a tab beside the files, on one sheet: what comes first and why, in sentences, what would change it, what counts, and one row for each option. *What counts for you* is prose with blanks. A blank is ink where the person's words said it or somebody set it, blue where Dobby assumed it, and a change counts at once. A value opens its source in *Why*; one that Dobby judged is blue, and its reason stands under the table. A mark under each measured value shows its place between the least and the most of its column, hollow and blue where Dobby judged it. The limit is one ink line through all rows, named at the head of the column; without one the head says whether less or more is better. Yes or no, years, what is not known and people have no mark. On a phone each thing that counts is a table of its own, so nothing scrolls sideways. There are no points or scores, because nobody can act on them. When the text recommends another option than the one that comes first now, the sheet says so and offers *Bring the text in line*. People are set out and never ranked.

**Code.** Numbered lines on the sheet, with a field to find something. A repaired file opens at *What changed*, which folds what is the same. In a document or a deck somebody handed over, it shows only the passages that changed, each under its heading or slide. A project has its files beside the code, those that run by themselves are named.

**Page.** Runs on the sheet in a frame of its own. *Point at something* takes the next tap and puts what was meant into *Go on with this job*; several places become a numbered list, from which each can be left out. A new version waits until somebody asks for it with *Show the new version*, because it begins the page anew. On a phone the page is part of the job: as high as it is, moved by the same finger, with *Full window* beside it. One that is made for a window, with a dialog or a bar that stays in view, keeps a frame of its own height. A press in the page can open a link or a telephone number that stands in its file, save data, copy, and open the source of a statement in *Why*. A line says so only when it was not done.

**How it went.** The stamp stands beside the heading, so nobody scrolls for the result, and the line ends with when, how long after it began and what is missing. The versions of the work in order, down the middle, each shown as what it is: its first lines, the words that changed, the corner of a sheet, the picture of a page. On the left what went into it, on the right what the checks found, for which file, what could not be checked, by name, and *Not checked* where no check ran. The line breaks where the job waited or was paused, and says where it got stuck. What did not come about has a dashed edge. A question stands above what was answered or assumed. Ink is for what a person said: what Dobby put together when somebody pressed *Go on* stands in black. At first sight there are at most five rounds, and an earlier one is told as one step. The newest is told in full up to five steps; a longer one is its beginning, its end and what lies between as one. Of a long list four are in view, with what people said, what is still asked and what was read before the rest. Assistants are a number, with names only for those at work and those that gave up. Whatever is left out is one press away. Everything can be pressed for the four rows of *Why* and leads to the version as it was; the whole record is at the end. The length of the line says nothing, and nothing says why unless the record does. An answer in one go is a sentence.

**Limits strip.** Money, working time and deadline in words, *Pause*, *Stop*, *All limits*. Permissions and the source rule only when they differ from the usual. Dashed underlines are editable in place.

**Limits sentence.** "Heron Large does the work, for up to $12.00 and 3 hours. *Change*". *Change* opens the same limits as prose with blanks. A dashed underline is a default; ink is a limit you changed for this job.

**New job.** A ruled, numbered sheet that starts with one line. The empty line asks what you want to have, see or try out, because more than documents can come back. Nothing lists what. Each line is one requirement, Enter makes the next, pasting a list makes several, and `N` focuses it. The lines join with newlines into `JobCreate.request`; the blanks map to `Limits`. Assumptions appear only after triage, so the sheet does not pretend to know them yet.

**Material.** One row for each thing that is handed over: letter, name, what it is for, *Remove*. A second line only for what somebody has to know, in bold: what was not read, what is hidden. The name opens what Dobby found in it, and lets a person show hidden values to the models. A long text, code or a table that is pasted becomes such a row in every field for words, byte for byte, and the sentences beside it stay words.

**Instruction.** Select words in the paper and choose *Change this*, or use *Tell Dobby* for the whole job. *After this step* or *Now, and drop what it is doing*. Then "Dobby read it, 09:53". A short ledger, not a thread, and never an answer.

**Approval.** Same three columns: terms, exact content in crop marks, then what changed and what it could give away. The agent's reason is last, in quotation marks and in blue. The scope of the approval is stated beside the button.

**Answer.** One slip of white, or the page, picture, sheet or file itself, with the room that it needs and a way to take it along in place of *Copy*. Several files have their tabs, as in any other job. *Why* stands beside it only where there is a statement, and the field to go on, with earlier rounds under it. The stamp and the line appear only when the answer is not complete. When it was and what it cost are in *Details*.

## Phone (below 960px)

The sheet is the screen. The margins become panels over its lower part, opened from a bar at the thumb: *Asked for* (with how many lines under it, and "13 of 14 met" once the job has ended), what stands beside the work by its name (*Look at* with the earliest date or how many things under it, *What it found*, *3 sources*, and *Why* when something is chosen), the amount with "spent" under it or *Details*, *Tell Dobby*. The last is filled only when nothing is open. The stamp of an ended job stands beside its title. While a job has not ended, the sum of its lines stands between the question and the work, with *All 14 lines* and under it only the lines with news: what is not met, and what is new since the text. All of them stand there as long as there is nothing to see. The work begins above 580px of 844, and above 680px while the job is at work, however many things are open; only texts that are all at their longest at once push it further, and it stays in sight. Tapping a claim opens *Why* while the passage stays visible above. The approval bar is Terms, changes, Decide, so sending takes two deliberate taps. The workbook shrinks to fit rather than scroll, because a clipped figure is a wrong figure. A wider sheet needs snapping by whole column. The desk becomes needs, new job, under way, finished, which is also its source order.

## Accessibility

- Landmarks, one `h1` a page, a skip link, native buttons, selects, popovers and tables.
- Claims are focusable and act as buttons, described by what *Why* says of them. Up and Down move between clauses. Left and Right switch tabs. Escape closes panels.
- Focus is a 2px ink outline with a gap, visible in both modes.
- Live drafting is not announced; results of your own actions are.
- Phone targets are 44px for main actions. Inline links in prose are smaller.

## Decisions after review

**Marks must not lie**
1. Crop marks go round exactly what will leave Dobby and nothing else. An approval has two views, *Changes since …* and *Exactly as sent*. Crop marks appear only on *Exactly as sent*. Approving switches to it. Approved marks never surround struck-out text. The page of the job shows a letter without them, because their words are on the page of the approval.
2. Every column of a view is derived from one server state object. When an action or job changes state, all of it changes. No column is patched by hand.
3. The stamp says one thing: *Waiting* (the line under the title says for whom), *Paused*, *Complete*, *Partial*, *Blocked* or *Stopped*. It is a word and opens nothing. A job at work has none, because the line under its title says more.
4. Money, time, *Pause* and *Stop* are visible at every width. Permissions and sources are named at the foot only when they differ from the usual, with the line that set them.
5. On a phone, the destination, whether it is outside the organisation and the number of changes sit directly above *Approve*.
6. Marks always come with words. A patch never appears without a sentence beside it, and the marks of the lines are named in their sum.

**Colour**
7. Blue means *supplied by Dobby and not confirmed*, and nothing else. That covers a use of material that Dobby guessed: a dashed blank in blue, plain for the default, ink once you chose. Ink comes from a person's words, a correction or a yes, never from an approval of something that contains it. Nobody is asked to confirm for its own sake, and nothing counts what is unconfirmed. Selection is neutral: a tint and an edge. Gateway statements, running checks and inserted text do not use blue.
8. The room is dark enough that the white sheet is unmistakable on a cheap monitor: at least 1.35:1 between sheet and room, plus a hairline.
9. Fixed wording has a bar and the word "Yours", in both modes. Which person fixed it, and when, is in *Why*.
10. Removed code is struck through with a "−", never red. Added code has a tint and a "+". Red stays a failed check.

**Trust**
11. The underline of a claim carries its state. Located and supported: none, only its number; a thin line comes while it is pointed at or chosen. Not judged: dashed. Partly supported: dotted. Contradicted, overstated or not found: wavy red. What is wrong is also said in words, in a note under the paragraph.
12. What a result lacks stands above it as one question or one list, never as both and never as a list of gaps. While a job runs, each line of what was asked for carries its own mark.
13. A failed line or a disagreement opens in *Why*, with what each file or source says.
14. Several passages under one claim are judged separately. Who judged stands in *Why*. Where the writer's own model is the only proof, *Not tried* says so.
15. A source rule or limit that came from a line of the brief says "Set by line 4".
16. An uncertain delivery is a question: "Did this email arrive?" What it was, and what went wrong, stand under it, and that it can stay open when nobody knows.

**Acting on the work**
17. Selecting words offers three verbs: *Change this*, *Keep this wording*, *Ask for proof*. *Tell Dobby* docks under the brief and never covers evidence, limits, *Pause* or *Stop*.
18. Every answer is a box of its own, like any other button: joined they looked like a table. All answers look alike, so the design never leans towards one. Dobby's advice is said in words, and a question of fact has none. The filled button is kept for the one step that moves work forward.
19. A button names its effect and how often: "Send this email once".
20. *Why it has to ask* lists the reasons in words: it read something private, it read something from outside, this would leave the building. Where the limits allow such a thing without asking, one sentence says why it asks all the same: a repeat of what was done comes before anything it has read.

**The desk**
21. Jobs under way are a list of titles with what they do. "Nothing new since 10:21" is said in words. No time line and no progress.
22. Spending is on the desk from 80% of the day's limit. What similar jobs cost stands beside the amount while it is changed.
23. One question at a time stands above the work, five at most before the rest is announced. An answer can be undone until Dobby has begun with it. On the desk a job that ended says the question with its reason, or only how many things need you. In every list, the line under a partial one says the first thing that is missing.

**Layout**
24. The margin shows what the open question needs, where to look, and what is selected. The leader line starts at the edge of the sheet, never between lines of text.
25. Deliverables that are web pages, PDFs, slides or workbooks are shown in an isolated frame or as rendered pages, with their claims listed in the right margin in page order.
