"""What a person reads about each check when it leaves a gap.

The name and the finding of a check are exact, for *Why* and for the model that repairs the work.
A person who has to decide reads one plain sentence about the result instead: it names no check and
says nothing of claims, clauses or cells in the notation of formulas. `gaps.py` puts it together.
"""

from dataclasses import dataclass

FINDING = "{finding}"  # what this check finds is a plain sentence already


@dataclass(frozen=True)
class GapWords:
    """`{it}` stands for the file: "the result", or its title when there are several."""

    wrong: str  # when it failed, unless the result says it more exactly
    whether: str  # completes "Nobody could check whether …"
    to_do: str = "Tell Dobby to correct it, or accept it as it is."


GAP_WORDS = {
    "request_answered": GapWords(
        FINDING,
        "all you asked for is there",
        "Tell Dobby what to add, or accept it without that.",
    ),
    "requirement_met": GapWords(
        FINDING, "this is met", "Tell Dobby to change it, or accept it as it is."
    ),
    "file_opens": GapWords(FINDING, "{it} opens"),
    "nothing_unfinished": GapWords(
        FINDING, "anything in {it} was left unfinished", "Tell Dobby to finish it, or accept it."
    ),
    "does_not_vouch": GapWords(
        "{it} says of itself that it was checked, which proves nothing.",
        "{it} praises itself",
        "Tell Dobby to take those words out, or accept them.",
    ),
    "locked_wording": GapWords(
        FINDING,
        "the wording you fixed is still there",
        "Tell Dobby to put your wording back, or accept the new one.",
    ),
    "cut_in_repair": GapWords(FINDING, "anything was lost while faults were corrected"),
    "citations_located": GapWords(
        "Something in {it} rests on words that are not in its source.",
        "the passages it cites are in the sources",
        "Tell Dobby to find another source or leave it out, or accept it.",
    ),
    "figures_match_sources": GapWords(
        "A figure in {it} is not the one in its source.",
        "the figures in {it} are those of the sources",
    ),
    "quotations_exact": GapWords(
        "{it} quotes words that its source does not have.",
        "its quotations are word for word",
        "Tell Dobby to quote exactly, or accept it as it is.",
    ),
    "facts_are_cited": GapWords(
        "{it} states something without saying where it is from.",
        "every fact in {it} has a source",
        "Tell Dobby to name a source or leave it out, or accept it.",
    ),
    "citations_support": GapWords(
        "{it} says more than its sources do.",
        "the sources say what {it} says",
        "Tell Dobby to correct it or leave it out, or accept it.",
    ),
    "conclusions_follow": GapWords(
        "{it} draws a conclusion that does not follow from what it rests on.",
        "its conclusions follow from what they rest on",
        "Tell Dobby to correct the conclusion, or accept it.",
    ),
    "conflicts_disclosed": GapWords(
        "Sources disagree on something, and {it} does not say so.",
        "its sources disagree with each other",
        "Tell Dobby to give both sides, or accept it as it is.",
    ),
    "not_quoted": GapWords(
        "{it} rests on a file that was not to be used as a source.",
        "{it} rests on a file that was not to be used as a source",
        "Tell Dobby to find another source or leave it out, or accept it.",
    ),
    "confidence_has_basis": GapWords(
        "{it} says in per cent how sure something is, and nothing shows how it knows.",
        "{it} shows why it is as sure as it says",
        "Tell Dobby to say it in words, or accept it.",
    ),
    "pages_reopened": GapWords(FINDING, "every page of {it} can be read"),
    "headings_in_order": GapWords(FINDING, "the headings of {it} are in order"),
    "tables_are_whole": GapWords(
        "A table in {it} has rows with too many or too few cells.", "the tables in {it} are whole"
    ),
    "links_lead_somewhere": GapWords(
        FINDING,
        "the links in {it} work",
        "Tell Dobby to correct or remove the link, or accept it.",
    ),
    "slides_laid_out": GapWords(FINDING, "everything on the slides fits"),
    "slides_legible": GapWords(FINDING, "the slides can be read from the back of a room"),
    "slides_complete": GapWords(FINDING, "any slide is empty"),
    "slide_notes": GapWords(
        FINDING, "every slide has notes", "Tell Dobby to write the notes, or accept it without."
    ),
    "no_formula_errors": GapWords(
        "A formula in {it} shows an error instead of a figure.",
        "the formulas in {it} work",
        "Tell Dobby to correct the formula, or accept it.",
    ),
    "formulas_not_typed_over": GapWords(
        FINDING,
        "any figure in {it} was typed where a formula belongs",
        "Tell Dobby to put a formula there, or accept it as it is.",
    ),
    "inputs_drive_results": GapWords(
        "The results in {it} do not follow when a figure is changed.",
        "the results in {it} follow when a figure is changed",
        "Tell Dobby to use formulas, or accept it as it is.",
    ),
    "totals_reconcile": GapWords(
        "A total in {it} is not the sum of its figures.",
        "the totals in {it} add up",
        "Tell Dobby to correct the total, or accept it.",
    ),
    "units_and_dates": GapWords(FINDING, "the figures and dates in {it} can be calculated with"),
    "text_not_cut_off": GapWords(
        "Some text in {it} is cut off by the cell beside it.",
        "all text in {it} can be read",
        "Tell Dobby to widen the column, or accept it as it is.",
    ),
    "records_accounted_for": GapWords(
        FINDING,
        "{it} deals with gaps and repeats in your data",
        "Tell Dobby how to treat them, or accept it as it is.",
    ),
    "totals_recomputed": GapWords(
        "Worked out a second time, a figure in {it} came out differently.",
        "the main figures in {it} come out the same a second time",
        "Tell Dobby to work it out again, or accept the figure.",
    ),
    "starts_up": GapWords(
        "The program does not start.",
        "the program starts",
        "Tell Dobby to repair it, or accept it as it is.",
    ),
    "tests_pass": GapWords(
        "The program fails its own tests.",
        "the program does its job",
        "Tell Dobby to repair it, or accept it as it is.",
    ),
    "nothing_broken": GapWords(
        "Something that worked before does not work any more.",
        "what worked before still works",
        "Tell Dobby to repair it, or accept it as it is.",
    ),
    "untested_parts_named": GapWords(
        "Part of the program was never tested, and its notes do not say so.",
        "its notes say what was not tested",
        "Tell Dobby to test it or say so in the notes, or accept it.",
    ),
    "patch_fits": GapWords(
        "The change cannot be applied to your file as it is.",
        "the change fits your file",
        "Tell Dobby to make it again from your file, or download the whole file and accept this.",
    ),
    "fails_then_passes": GapWords(
        "The fault is still there.",
        "the fault is gone",
        "Tell Dobby what you see when it fails, or accept it as it is.",
    ),
    "files_changed": GapWords(FINDING, "anything else was changed"),
    "opens_in_browser": GapWords(
        "The page does not open cleanly on every screen.",
        "the page opens on a desktop and a phone",
        "Tell Dobby to repair the page, or accept it as it is.",
    ),
    "accessible_basics": GapWords(
        "Some people could not read or use the page, for example without a mouse.",
        "everybody can use the page",
        "Tell Dobby to make it usable for everyone, or accept it as it is.",
    ),
    "interactions_work": GapWords(
        "Something on the page does not do what its reader expects.",
        "the page does what its reader expects",
        "Try it yourself, then tell Dobby what is wrong or accept it.",
    ),
    "media_plays": GapWords(
        "The recording has nothing in it.",
        "the recording plays",
        "Play it yourself, and accept it if it is right.",
    ),
    "runs_alone": GapWords(
        "The page does not open by itself without an error.",
        "the page works without the internet",
        "Tell Dobby to repair the page, or accept it as it is.",
    ),
    "controls_respond": GapWords(
        "A button or field on the page causes an error.",
        "the buttons and fields of the page work",
        "Try it yourself, then tell Dobby what is wrong or accept it.",
    ),
    "page_as_it_stands": GapWords(
        "Something on the page does not work.",
        "the page works as it was handed over",
        "Try it yourself, then tell Dobby what is wrong or accept it.",
    ),
    "fits_the_paper": GapWords(FINDING, "{it} comes out of a printer as it should"),
    "result_reviewed": GapWords(
        FINDING,
        "{it} would lead somebody to do the wrong thing",
        "Tell Dobby to correct it, or accept it if it is right.",
    ),
    "answers_hold": GapWords(
        "The page marks an answer wrongly.",
        "the answers on the page are right",
        "Look at the question, then tell Dobby the right answer or accept it.",
    ),
    "same_result_again": GapWords(
        FINDING,
        "the experiment gives the same result again",
        "Tell Dobby to make it repeatable, or accept it as it is.",
    ),
    "conditions_recorded": GapWords(
        FINDING,
        "{it} says under which conditions it was done",
        "Tell Dobby to add it, or accept it as it is.",
    ),
    "monitoring_is_set": GapWords(
        FINDING, "it is clear when it acts and when it ends", "Tell Dobby what it should be."
    ),
    "actions_as_approved": GapWords(
        FINDING, "what was done is what was approved", "Look at what was done, and decide there."
    ),
    "says_only_what_happened": GapWords(
        FINDING,
        "{it} reports only what happened",
        "Tell Dobby to take that out, or accept it if it did happen.",
    ),
    "private_stays_inside": GapWords(
        FINDING,
        "anything private left Dobby",
        "It cannot be called back. Accept it if it was right to send.",
    ),
    "secrets_stayed_hidden": GapWords(
        FINDING,
        "a password or key stands in the result",
        "Tell Dobby to take it out, or accept it if it belongs there.",
    ),
    "recommendation_matches": GapWords(
        FINDING,
        "the text recommends what comes first",
        "Tell Dobby to bring the text in line, or accept it as it is.",
    ),
    "facts_agree": GapWords(
        "The files give different figures for the same thing.",
        "the files give the same figures",
        "Tell Dobby which figure is right, or accept it as it is.",
    ),
    "sources_allowed": GapWords(
        "The result rests on a source that your limits do not allow.",
        "every source is one you allow",
        "Tell Dobby to do without that source, or accept it.",
    ),
    "supplied_files_read": GapWords(
        "Not every file you gave was opened.",
        "every file you gave was opened",
        "Tell Dobby to read the rest, or accept it without.",
    ),
    "material_covered": GapWords(
        "Not all of your material was read.",
        "all of your material was read",
        "Tell Dobby to read the rest, or accept it without.",
    ),
    "rules_followed": GapWords(
        "The result breaks one of the rules you gave.", "the result keeps the rules you gave"
    ),
    "look_followed": GapWords(
        "{it} does not look like the file you gave.", "{it} looks like the file you gave"
    ),
    "nothing_left_over": GapWords(
        "Something from the example is still in {it}.",
        "anything from the example is still in {it}",
        "Tell Dobby to take it out, or accept it.",
    ),
    "reader_review": GapWords(FINDING, "anything in {it} would mislead its reader"),
}
