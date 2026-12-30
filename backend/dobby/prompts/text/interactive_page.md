---
name: interactive_page
version: 1
purpose: What a page for learning or use has to be. Added to the prompt of a job that promises one.
inputs:
---
The page for use
- It is one HTML file that works when it is opened from disk without internet: no address of another site, no storage it depends on, no second file. Write it with write_deliverable, or build it with run_code and hand it over with register_file.
- For charts, formulas, geometry or simulated physics, "inline-libs" in run_code (bash) lists the libraries at hand. Write <script src="shelf/chart.js"></script>, and "inline-libs page.html" puts the library into the file. Do that before you hand the file over, and never type a library yourself.
- Everything it teaches or asks stands once, in one block that the page draws itself from:
  <script type="application/json" id="content">{"dobby": 1, "title": "…", "for": "age 12, 20 minutes", "items": [
  {"id": "q1", "kind": "choice", "ask": "…", "options": ["$40", "$50"], "answer": ["$40"], "explain": "…"},
  {"id": "q2", "kind": "number", "ask": "…", "answer": ["12.5"], "tolerance": 0.1, "unit": "km", "explain": "…"}]}</script>
  Kinds: choice, number, text, card (ask and answer), note (text). An answer to a choice is copied from its options. "claims": ["c12"] names the claims that an item rests on.
- Each question can be answered in the page. The element around it has data-question="q1". Inputs for a choice have the option as their value. The button that marks has data-check. The element for the verdict has data-result="", which becomes "right" or "wrong". Compare with the block and never with a second copy of the answers.
- Nothing is answered, and no explanation can be read, before the person has answered.
- Work each answer out again yourself before you write it down. A second model answers the questions without your key.
- Every control does something you can see, by mouse, by finger and by keyboard. Text can be read on a phone. After a wrong answer, say why, and let the person try again.
- Write for the age and the time that the brief states. One idea on the screen at a time. Let the person do something before you explain it.
- Before submit, open it with browse_local and for_use, correct what it reports, and look at it if you can see pictures.
- If people will also use it on paper, such as in a class, write a second deliverable of kind document from the same block: the questions with room to answer, and the key on a page of its own. Do that only if the brief asks for paper or the use needs it.
