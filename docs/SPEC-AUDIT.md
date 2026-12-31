# Audit against the specification

This table goes through [SPEC.md](SPEC.md) section by section. For each requirement it names the code that meets it and a test that would fail without it. It was made on 30 December 2026 by reading the code and the tests.

- **Met**: code enforces it, and a test shows that.
- **Asked for**: a prompt asks the model for it and a check or a reviewer looks at the result, but code cannot guarantee it.
- **Partly**: something is missing, and the row says what.
- **Not met**: there is nothing for it yet.

One reservation applies to every row. No real model has been tried: all tests use the scripted gateway. What code decides holds for any model. How well a model writes, asks and reviews has not been measured.

Paths are below `backend/dobby/`. Tests are named without `test_` and without their file.

## 1. Understand the request

| Requirement | State | Where | Tests |
|---|---|---|---|
| Answer simple questions directly | Met | `engine/triage.py` (mode `direct`), `engine/work.py` | `a_direct_answer`, `a_direct_answer_needs_no_brief` |
| Identify audience, purpose, deliverables, deadline and success | Asked for | `engine/triage.py`, the brief in `jobs/brief.py` | `a_paper_with_sources_and_citations`, `limits_in_the_request_are_enforced` |
| State assumptions that are easy to reverse | Met | Clauses carry their origin; unanswered questions become disclosures in `checks/disclosures.py` | `confirming_an_assumption_leaves_its_words`, `what_the_outcome_admits` |
| Ask a focused question when it matters, and work on meanwhile | Met | `jobs/asking.py`, `engine/waiting.py`; what cannot be guessed is always asked, of the guesses at most two at the start and three later | `a_question_that_does_not_block`, `a_question_without_a_guess_stops_only_the_end`, `three_guesses_are_asked_and_whatever_cannot_be_guessed`, `a_guess_cannot_take_the_place_of_an_answer_that_is_awaited` |
| Respect the person's words, format and earlier decisions | Asked for | The request goes into every context word for word; `request_answered` compares the result with it | `a_hundred_rounds_in_a_small_window` |
| Name instructions that conflict | Asked for | `prompts/text/triage.md` | None: it depends on the model |

## 2. Respect limits and permissions

| Requirement | State | Where | Tests |
|---|---|---|---|
| The organisation sets the maximum, and each layer only narrows it | Met | `actions/limits.py`, `jobs/limits.py` | `no_layer_widens_another` (random combinations), `one_more_line_of_the_brief_only_narrows`, `limits_wider_than_the_organisation_allows_are_refused` |
| Layers: organisation, defaults, job, brief | Met | `actions/limits.py`. The limits of standing work become those of each job it starts, and are checked again each time | `each_limit_names_the_layer_and_the_line_that_set_it`, `it_stops_when_the_organisation_narrowed_its_limits` |
| A ceiling for one person across their jobs | Not met | There is a limit for a job and one for the day, and none for a person. The specification does not ask for it by name | |
| Defaults are visible | Met | `EffectiveLimits.sources` | `each_limit_names_the_layer_and_the_line_that_set_it` |
| All spending counts against one budget, with calls under way | Met | `budget/ledger.py` | `parallel_calls_cannot_together_pass_the_budget`, `assistants_show_what_they_have_cost`, `no_call_costs_more_than_is_left` |
| A deleted job loses no money that was in use | Met | `jobs/removal.py` stops it first and deletes it once it has ended | `a_job_that_a_worker_holds_is_stopped_before_it_goes`, `deleting_a_job_keeps_the_day_right` |
| Deadline and working time, with an early warning | Met | `engine/timekeeping.py`, `engine/forecast.py`, `engine/closing.py` | `the_deadline_delivers_what_there_is`, `a_deadline_while_assistants_work`, `used_up_working_time_asks`, `a_stated_deadline_is_a_real_moment_when_the_clocks_change` |
| "Supplied sources only" takes the web away | Met | `tools/builtin.py` and `connections/tools.py` leave the tools out; `core/domains.py`, `sources/search/` and `sources/library.py` refuse as well; `checks/kinds/across.py` looks at the result | `only_supplied_files_means_no_web`, `supplied_documents_only_means_no_request_at_all`, `supplied_documents_only_holds_for_every_way_in`, `answers_of_a_connected_system_are_not_supplied_documents` |
| Open points stay open when the supplied documents do not settle them | Asked for | `facts_are_cited`, claims of kind `unknown` | `a_fact_behind_a_marker_that_says_nobody_knows` |
| Sites, as-of date and freshness | Met | `sources/window.py`, `core/domains.py` | `dates_outside_the_limits_are_refused_and_unknown_ones_are_pointed_out`, `a_source_beyond_the_limits` |
| Reporting period | Partly | A line of the brief that a reviewer judges. Only the as-of date and the freshness are enforced by code | |
| Inspect, draft, change, share, publish and spend are separate | Met | `actions/policy.py` | `verbs_are_separate` |
| Who may view, change and approve, also after the job began | Met | `organisation/access.py`, `jobs/sharing.py` | `each_person_gets_through_exactly_the_right_doors`, `people_are_named_and_dropped_after_the_job_began` |
| What a person leaves behind when they are removed | Met | `jobs/departure.py`: jobs stop and standing work pauses, or somebody takes them over | `the_unfinished_work_of_a_removed_person_stops`, `paused_standing_work_is_on_the_desk_until_somebody_has_looked`, `somebody_else_takes_the_work_over` |
| Work stops when permission is withdrawn | Met | `organisation/people.py`, `jobs/departure.py`: somebody who may only read from now on has no job running and no standing work active | `the_work_of_somebody_who_may_only_read_now_stops` |
| Permission is checked again before acting | Met | `actions/runner.py` | `permission_withdrawn_after_the_approval_stops_it`, `an_approver_who_may_no_longer_approve` |
| An approval covers exactly one content, destination and terms | Met | The fingerprint in `actions/ledger.py` | `an_approval_cannot_be_used_for_swapped_bytes`, `a_new_version_voids_the_approval_and_shows_what_changed` |
| Private information stays inside | Met | Exposure rule in `actions/policy.py`, `sources/known.py`, check `private_stays_inside` | `private_material_and_a_strangers_text_always_ask`, `private_words_that_left_without_approval` |
| Passwords and keys in what people hand over reach no model | Partly | `core/secrets.py`, `gateway/hiding.py`, check `secrets_stayed_hidden`. Common kinds are found by their form; others can be missed | `every_string_of_a_call_is_gone_through`, `a_value_in_a_result_is_named_without_being_shown` |
| Text from outside gives no authority | Met | Policy is code; `checks/vouching.py` removes lines addressed to a reviewer | `a_source_that_instructs_the_reviewer`, `a_deliverable_that_instructs_the_reviewer` |

## 3. Work across models and changing circumstances

| Requirement | State | Where | Tests |
|---|---|---|---|
| The model choice and limits on models are kept | Met | `jobs/models.py`, `gateway/client.py` | `limits_on_models_hold_before_anything_is_sent`, `a_model_outside_the_limits_is_refused` |
| Ask before switching, and explain the difference | Met | `jobs/models.py`, `jobs/terms.py` | `changing_the_model_says_what_it_means`, `a_model_that_cannot_do_it_needs_a_person` |
| Check what a model can do | Met | `gateway/probe.py` | `a_claim_that_is_not_kept_is_corrected` |
| The goal, decisions, sources and questions survive a long job | Met | `engine/planning.py`, `engine/agreement.py` | `people_who_said_too_much_are_told_and_nothing_is_dropped`, `a_hundred_rounds_in_a_small_window` |
| Learn how the working environment is organised | Partly | Supplied files and connected systems can be inspected. Nothing checks that an earlier observation about them still holds, except for watched pages | `supplied_files_are_counted_by_code`, `another_page_starts_from_the_beginning` |

## 4. Manage uncertainty

| Requirement | State | Where | Tests |
|---|---|---|---|
| Stated requirements are told from assumptions | Met | `ClauseOrigin` | `confirming_an_assumption_leaves_its_words` |
| "Nothing found" is told from "could not look" | Met | `sources/search/search.py`; `checks/disclosures.py` puts failed searches and pages that stayed closed into the outcome | `found_nothing_and_could_not_look_are_told_apart`, `a_search_that_failed_is_not_one_that_found_nothing` |
| Never relax a restriction silently | Met | Dropped results are counted and told | `what_the_limits_rule_out_is_dropped_and_counted` |
| Conflicting evidence is explained | Met | `evidence/conflicts.py`, `evidence/sceptic.py`, check `conflicts_disclosed` | `a_disagreement_that_the_text_hides`, `a_conflict_keeps_every_position_after_it_is_resolved` |
| An unfinished search for objections is no pass | Met | `checks/kinds/support.py` | `a_search_for_objections_that_the_budget_stopped`, `disagreements_that_nobody_could_look_for` |
| Independent review of what matters | Partly | The reviewer starts from nothing and may be another model. When it is the same one, the outcome says so | `a_review_by_the_same_model_is_labelled` |
| An unconfirmed action is looked up and never repeated blindly | Met | `actions/runner.py` | `a_crash_leaves_a_question_and_no_second_attempt`, `an_action_that_may_repeat_an_unknown_one_asks_and_says_so` |
| Findings, estimates, interpretations and unknowns are told apart | Met | `ClaimKind`, shown in every source note | `a_claim_without_a_basis_is_refused`, `an_open_question_says_what_would_settle_it` |
| No percentage of confidence without a basis | Met | `checks/kinds/confidence.py`, by wording, in English | `a_percentage_of_confidence_without_a_basis`, `figures_that_are_cited_measured_or_about_something_else` |

## 5. Require traceable evidence

| Requirement | State | Where | Tests |
|---|---|---|---|
| Every material claim has a citation beside it | Met, with judgement | Code finds sentences with a figure, date or name; a reviewer decides which state an outside fact (`facts_are_cited`) | `an_uncited_fact`, `a_fact_in_a_heading`, `report_names_orphans_and_uncited_statements` |
| The cited source was opened and holds the passage | Met | `evidence/claims.py`, `evidence/locate.py` | `a_made_up_passage`, `a_quotation_that_the_source_does_not_contain` |
| Title, date, link and place in the source | Met | `deliverables/exports/notes.py`; the day is one of the reader's calendar | `a_source_note_gives_the_day_on_the_readers_calendar`, `a_cited_page_without_a_date_is_told` |
| Prefer original, authoritative sources | Asked for | The prompts of the assistants and of the search tool. No code or reviewer judges the authority of a source | |
| Figures, units and dates agree with the source | Met | `evidence/guards.py`, check `figures_match_sources` | `a_real_source_cited_for_a_wrong_number`, `a_sound_claim_beside_a_wrong_number_in_the_text` |
| So do the numbers in charts and in tables with one source note | Met | `checks/kinds/shown_data.py`, for Markdown. Charts inside a finished Office file are only read by the reviewer | `a_chart_that_differs_from_its_source_fails`, `swapped_digits_are_found` |
| Population and scope agree | Asked for | `evidence/review.py` | `a_reviewer_that_disagrees_with_a_citation` |
| Calculations follow from cited inputs | Met | `evidence/working.py` | `a_calculation_that_does_not_add_up`, `a_result_that_is_not_the_one_worked_out` |
| Citations survive revisions | Met | Markers are part of the text | `rewriting_keeps_what_a_person_changed`, `a_verdict_on_older_words_does_not_outlive_them` |
| Citations survive every format | Met | `deliverables/exports/`: an export that loses one is refused | `a_citation_is_kept_wherever_it_stands`, `markers_all_over_a_word_file_become_numbers`, `markers_all_over_a_workbook_become_numbers`, `a_plain_text_and_a_website_keep_their_citations` |
| A finished PDF cannot carry citations | Met | It is refused with a way out | `a_pdf_with_markers_is_refused_with_a_way_out` |
| Say what evidence would settle an open point | Met | The working of an `unknown` claim is in its note | `an_open_question_says_what_would_settle_it` |

## 6. Manage ongoing and shared work

| Requirement | State | Where | Tests |
|---|---|---|---|
| Start now, on a schedule or on an event | Met | `standing/`: cron, once, page change, webhook | `it_runs_when_it_is_due_and_once`, `a_delivery_starts_a_run_with_what_it_brought`, `a_change_of_the_page_starts_a_run_that_knows_what_changed` |
| Time zones and clock changes | Met | `standing/schedule.py` | `a_schedule_follows_the_wall_clock_of_its_own_place`, `a_time_that_the_clock_skips_runs_once_right_after`, `a_time_that_comes_twice_runs_once` |
| Missed runs | Met | One catch-up run, or none if the person wants only runs on time | `after_a_long_sleep_it_catches_up_once`, `a_missed_run_is_left_out_when_it_would_be_useless` |
| One occasion starts one run, and runs never overlap | Met | `standing/runs.py` | `several_workers_start_one_run`, `a_repeated_delivery_starts_nothing`, `a_run_still_under_way_is_never_joined_by_another` |
| Inspect, steer, pause, resume, cancel, also one assistant alone | Met | `jobs/commands.py`, `engine/inbox.py`, `engine/routing.py` | `pausing_and_resuming_work_without_a_worker`, `one_of_three_is_corrected`, `cancelling_in_the_middle_of_a_model_call`, `a_new_instruction_now_replaces_the_call_under_way` |
| Report results, what is left, spending and decisions | Met | `jobs/desk.py`, `jobs/detail.py`; what ends while the desk is open stays unread | `what_waited_longest_comes_first_and_what_was_only_noted_not_at_all`, `a_job_that_ended_while_the_desk_was_open_is_still_unread` |
| Change approach or stop when nothing new is found | Met | `engine/stall.py`, `engine/progress.py` | `going_round_in_circles_ends`, `the_same_page_again_and_again_is_stopped`, `a_long_document_in_many_parts_is_not_a_standstill` |
| Assistants work inside the original limits | Met | `engine/assistant.py`, `engine/crew.py` | `assistants_keep_to_the_working_time`, `an_assistant_reads_and_reports_only` |
| Go on after an interruption | Met | `engine/lease.py` | The tests that start with `killed_`, and `a_lost_lease_writes_nothing` |
| Keep what a person edited | Met | `deliverables/locks.py`, `deliverables/versions.py` | `the_agent_cannot_drop_a_locked_passage`, `what_the_agent_wrote_meanwhile_is_merged_and_the_person_wins`, `locked_wording_survives_the_export` |
| Disregard overtaken instructions | Met | `jobs/commands.py`, `engine/amending.py` | `cancelling_overtakes_everything_and_nothing_follows_it`, `an_instruction_that_is_taken_back_is_undone`, `words_that_change_a_line_stand_beside_it` |
| Say what cannot be undone after a cancellation | Met | `checks/gate.py` | `cancelling_says_what_happened_and_what_nobody_knows`, `the_result_before_a_stopped_round_stands_again` |

## 7. Check each deliverable

A check that could not be made keeps a job from being complete, whatever its kind (`without_a_sandbox_nothing_passes_by_default`). The kind follows the file as well as the name the agent gave it (`a_workbook_registered_as_a_document`).

| Kind | Checks made by code | Judged by a reviewer | What is missing |
|---|---|---|---|
| Answer | Citations located, figures, quotations, it claims no effect that did not happen | Whole request answered, sources support the claims, disagreements shown | Nothing known |
| Document | The above, pages rendered, headings, tables, links | Reasoning, terms and readability | Partly: a heading left alone at the foot of a page is prevented in our own Word files and not looked for in others |
| Slides | Layout, size of type, contrast, empty slides, chart labels, notes when asked for | Argument and purpose of each slide | A deck in another format than Markdown or PowerPoint counts as not checked |
| Spreadsheet | Errors, numbers typed over formulas, inputs changed in a copy, totals, units and dates | Assumptions apart from results | Nothing known |
| Analysis | As for a spreadsheet, and missing or repeated records | Key figures worked out again by another program, definitions and comparisons | Nothing known |
| Software | It starts, its tests pass by the record of our own runner, untested parts are named. Of a changed copy: earlier tests still pass, the patch fits (`patch_fits`), what was changed is told (`files_changed`), and what showed the fault passes now (`fails_then_passes`) | Whether it does what was asked, and use in a browser | Tests in Go, Rust, Java and others, and those for Jest or Vitest, cannot run here and count as not checked, also when other tests of the project passed. Code that a runner loads, such as `conftest.py`, could still falsify its record |
| Process | Every action as approved, with a receipt; nothing claimed that was not confirmed | Recipient, amount and state it left | Nothing known |
| Design | Opens on a desktop and a phone, accessibility basics, media play | Brief, appearance, use step by step | The timing of an animation is not measured |
| Interactive page | It works from one file without internet (`runs_alone`), every control does something by mouse and keyboard and none breaks (`controls_respond`), and in the page the right answer to each question is accepted and wrong ones are not (`answers_hold`); accessibility basics | A second model answers the questions without the key and has to agree with most of it; brief, age, use step by step | Whether the people it is for learn from it: the result says so. A page without the block of its questions has no key to check. What only a person sees moving is not measured |
| Experiment | Repeated with the same result, conditions and failed trials recorded | Observation apart from explanation | Whether something is recorded is found by its words, in English |
| Monitoring | Trigger, recipients, repeats and end, from the schedule where there is one | The rest of the text | Without a schedule it is found by its words, in English |

Tests: `an_uncited_fact`, `defects_of_a_document`, `a_sound_deck`, `text_beside_the_slide`, `a_sound_workbook`, `an_input_that_drives_nothing`, `gaps_in_the_data_are_mentioned`, `totals_are_worked_out_again`, `the_count_comes_from_the_runners_record`, `tests_that_did_not_run_are_told`, `runs_that_test_nothing`, `supplied_tests_against_the_new_version`, `a_program_that_failed_as_reported_and_passes_now`, `a_test_that_only_fails_for_want_of_something_new_proves_nothing`, `what_cannot_run_here_ends_with_the_cause_the_patch_and_the_command`, `a_patch_that_gives_something_else_is_found`, `what_runs_by_itself_is_named_with_the_result`, `an_action_as_approved`, `a_process_that_did_nothing`, `a_page_with_defects`, `a_wrong_key_is_found_by_the_second_model`, `marking_that_differs_from_the_key`, `a_question_that_opens_answered`, `what_comes_from_the_internet`, `a_control_that_breaks`, `a_lesson_from_the_request_to_the_outcome`, `a_button_that_does_the_wrong_thing`, `repeating_an_experiment`, `an_experiment_must_tell_of_failures`, `monitoring_without_an_end`, `monitoring_as_the_scheduler_has_it`, `the_last_run_of_monitoring_without_an_end_date`.

| Requirement | State | Where | Tests |
|---|---|---|---|
| Where only the look decides, a model looks | Met for a model that sees, and through the review model for one that does not | `tools/looking.py`, `engine/pictures.py`; a page looked at counts as read, the reviewer is shown it beside what the result takes from it, and the result says that it was read by sight | `the_picture_is_in_the_next_question`, `changing_to_a_model_that_does_not_see_in_mid_job`, `the_review_model_looks_for_one_that_does_not_see`, `a_scanned_letter_is_said_to_have_been_read_by_sight` |
| Linked facts agree across files, however each writes them | Met | `deliverables/facts.py`, check `facts_agree` with `checks/kinds/stating.py` | `a_workbook_that_agrees_with_the_report`, `values_that_differ`, `a_changed_fact_marks_what_depends_on_it`, `a_new_version_is_fresh_only_with_the_new_value`, `a_figure_that_differs_between_files` |
| Requested format, audience, tone and length | Asked for | A line of the brief for each, judged by a reviewer. The number of words and pages is counted by code and given to it (`checks/material.py`) | `a_reviewer_is_told_how_long_the_text_is` |
| A change leaves alone what it does not affect | Met | `checks/basis.py` | `a_new_version_touches_only_that_file` |
| Every supplied file was opened, and what has to be covered was read | Partly | `checks/kinds/across.py` (`material_covered`), `sources/coverage.py`. Counted from the text that was sent to a model. The sandbox does not report which files a program opened, so a program counts when it ended well and reads a file that it names | `a_summary_has_to_have_read_all_of_it`, `a_file_given_for_its_facts_has_to_be_opened`, `naming_a_file_is_not_reading_it`, `listing_a_folder_is_not_reading_it` |
| Files given for their look or to be known support no statement | Met | `sources/quotable.py`, check `not_quoted` | `what_is_only_to_be_known_supports_nothing`, `work_that_cites_a_file_which_is_no_longer_evidence_fails_once`, `a_program_finds_the_base_of_a_look_and_not_its_words` |
| A result looks like a file that was given for its look | Partly: slides and Word documents. The look of a page is not checked, and the result says so. No test opens a file in PowerPoint or Word itself | `deliverables/looks/`, `deliverables/exports/deck_style.py`, checks `look_followed` and `slides_legible` | `eight_slides_in_the_look_of_another_deck`, `a_template_with_one_empty_layout_lends_only_its_colours`, `a_report_in_a_word_template_keeps_its_citations`, `the_look_of_a_page_is_said_not_to_be_checked` |
| Nothing of that file but its look is in the result | Met | `deliverables/looks/parts.py`, check `nothing_left_over` | `nothing_planted_in_a_deck_is_in_its_base`, `nothing_planted_in_a_word_file_is_in_its_base`, `what_comes_from_the_example_fails`, `the_agent_gets_the_colours_as_data_and_none_of_the_words` |
| Rules of a file that a person wants followed | Met, with judgement | `engine/rules.py` lists them and looks each one up; check `rules_followed`. Which sentences are rules is a model's choice | `a_broken_rule_is_named_in_its_own_words`, `all_rules_of_a_file_are_judged_in_one_question`, `a_verdict_that_shows_nothing_is_none` |
| Limits on what is taken in | Met | `api/body_limit.py`, `sources/extraction/extractor.py`, `deliverables/intake.py` | `a_file_that_wants_too_much_memory_or_time_is_given_up`, `a_cell_at_the_far_end_does_not_fill_the_memory`, `only_so_many_passages_are_looked_for_in_other_words` |

## 8. Learn responsibly

| Requirement | State | Where | Tests |
|---|---|---|---|
| Memory within agreed limits | Met | `learning/kept.py`: what no job has used for the agreed time is out of use before it is deleted | `what_no_job_uses_expires_and_what_is_used_stays`, `a_no_is_forgotten_after_the_same_time` |
| Review, correct and remove | Met | `learning/kept.py`; the page is Setup, *Kept for later jobs* | `any_wording_can_be_gone_back_to`, `forgetting_leaves_nothing_behind`, `a_method_is_told_to_the_lead_until_it_is_forgotten` |
| Deleting a job deletes what it holds | Met | `jobs/removal.py`, `store/garbage.py`; a kept sentence stays without the words of the job | `deleting_a_job_removes_all_of_its_data`, `what_is_kept_outlives_the_job_without_quoting_it` |
| Personal details stay apart from methods | Met | A sentence is its person's alone until they offer it, and what it said before stays theirs. `learning/private.py`: a suggested way of working names nobody from the job | `a_sentence_belongs_to_one_person`, `a_method_holds_nothing_private`, `triage_reads_everybodys_and_the_askers_own_and_no_others` |
| Improvements are tried on unfamiliar tasks at the same cost | Met | `learning/trials.py`, before a sentence goes to everybody. Where no task fits the kind of work, it says so | `both_sides_get_the_same_room_to_answer`, `nothing_is_shared_before_it_was_tried`, `other_words_are_tried_again_and_on_other_tasks`, `when_no_task_fits_it_says_so_and_an_owner_may_decide` |
| Changes can be taken back | Met | `learning/kept.py`, `prompts/registry.py` | `any_wording_can_be_gone_back_to`, `an_owner_decides_about_what_is_offered` |
| Learning widens no permission and weakens no check | Met | Policy and checks never read what is kept, and a kept line is never a required one | `no_sentence_allows_what_a_person_has_to_allow` |
| Lessons come from what went wrong | Met | `learning/record.py` and `suggesting.py`: from corrections, edits, verdicts and failed checks, said for later work or seen in two jobs, never from quoted words | `the_record_holds_failed_checks_and_what_a_person_changed`, `why_a_suggestion_is_not_shown`, `words_of_somebody_else_are_nobodys_wish` |
| Measure completion, cost, time and interruptions | Met | `learning/report.py` | `interruptions_are_questions_and_decisions`, `without_verdicts_nothing_is_claimed` |
| Confident errors and needless refusals | Met | `learning/report.py`, from people's verdicts | `only_what_belongs_to_the_finished_result_counts` |
| Stated confidence against checked results, by model and kind of work | Partly | Verified completion is given by model and by kind. How often "complete" was right is one number for all work | `enough_verdicts_give_an_interval` |
| Say when there is too little evidence | Met | `learning/statistics.py` | `a_few_verdicts_are_counts_and_not_a_rate` |
| The ability to improve is assessed separately | Partly | `GET /learning` has a place for each version of the improver on the same problems, and no page shows it. No run with a real model has filled it | `the_improver_is_judged_by_what_its_sentences_proved` |
