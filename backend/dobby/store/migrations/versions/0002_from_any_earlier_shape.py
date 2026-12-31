"""from any earlier shape of 0001

Revision: 0002
Follows: 0001

Until now 0001 was changed in place, so a database that says "0001" has the tables of the day on
which it was made. This adds what is missing to any of them, back to the first version that could
run a job. A new database has everything already and passes through unchanged.

What an old row cannot say gets the value that the code reads as "nothing recorded". What it said
in a form that is gone is said again in the present one. Two things are not carried over: notices,
which the desk now works out by itself, and memories that somebody had retired.
"""
# ruff: noqa: S608 -- every word of the statements is written here

import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import PurePosixPath
from typing import Any

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A change of a table must not meet rows whose references are still to be checked.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    earlier = _Earlier()
    every_table: Any = context.script.get_revision("0001").module
    every_table.op = earlier  # says again what there has to be, and only what is missing is made
    try:
        every_table.upgrade()
    finally:
        every_table.op = op
    _instructions(earlier)
    _questions(earlier)
    _brief()
    _agents(earlier)
    _material(earlier)
    _rounds(earlier)  # these keep how all of the above stands
    _outcomes(earlier)
    _kept_sentences(earlier)
    _the_rest(earlier)
    for add in earlier.afterwards:
        add()
    _drop_what_is_gone(earlier)


def downgrade() -> None:
    raise NotImplementedError("There is no way back from 0002. Restore a backup from before it.")


# --- The shape ------------------------------------------------------------------------------------

_BY_TYPE = (  # any other is a number
    (sa.String, "''"),
    (sa.Boolean, "false"),
    (sa.DateTime, "now()"),
    (sa.ARRAY, "'{}'"),
    (sa.JSON, "'[]'"),
)
_NOTHING_RECORDED = {  # where it is not what the type suggests
    "clauses.round": "1",
    "commands.keep": "'now'",
    "commands.round": "1",
    "files.origin": "'{}'",
    "files.receipt": "'{}'",
    "files.untrusted": "true",
    "gateways.sealed_parts": "'{}'",
    "gateways.secret_headers": "'{}'",
    "gateways.sign_in": "'{}'",
    "job_files.quotable": "true",
    "job_files.use": "'facts'",
    "job_files.use_origin": "'default'",
    "jobs.rules_version": "2",
    "messages.kind": "'said'",
    "notes.round": "1",
    "outcomes.ended_by": "'handed_in'",
    "questions.asked": "true",
    "questions.changes": "'result'",
    "rounds.choices": "'{}'",
    "rounds.facts": "'{}'",
    "rounds.materials": "'{}'",
    "rounds.mode": "'substantial'",
    "rounds.rules_version": "2",
    "strands.round": "1",
}


class _Earlier:
    """Stands in for `op` while 0001 runs. What is there already is left as it is."""

    def __init__(self) -> None:
        found = sa.inspect(op.get_bind())
        self.columns = {
            table: {column["name"] for column in found.get_columns(table)}
            for table in found.get_table_names()
        }
        self._names = {
            each["name"]
            for table in self.columns
            for each in (
                *found.get_indexes(table),
                *found.get_unique_constraints(table),
                *found.get_foreign_keys(table),
            )
        }
        # One version had most of what a round needs in its tables, and no code yet that filled it.
        self.kept_no_rounds = self.lacked("rounds.mode")
        self.afterwards: list[Callable[[], object]] = []  # once the rows have their values

    def lacked(self, name: str) -> bool:
        """Whether a table, or the column "table.column", had to be made."""
        table, _, column = name.partition(".")
        return table not in self.columns or (bool(column) and column not in self.columns[table])

    def f(self, name: str) -> str:
        return op.f(name)

    def create_table(self, name: str, *parts: Any) -> None:
        if self.lacked(name):
            op.create_table(name, *parts)
            return
        table = sa.Table(name, sa.MetaData(), *parts)
        for column in table.columns:
            if self.lacked(f"{name}.{column.name}"):
                _add_column(name, column)
        for constraint in table.constraints:
            if constraint.name not in self._names:
                self._constrain_later(name, constraint)

    def create_index(self, name: str, table: str, columns: Sequence[Any], **options: Any) -> None:
        if name not in self._names:
            self.afterwards.append(lambda: op.create_index(name, table, columns, **options))

    def _constrain_later(self, table: str, constraint: Any) -> None:
        match constraint:
            case sa.UniqueConstraint():
                columns = [column.name for column in constraint.columns]
                self.afterwards.append(
                    lambda: op.create_unique_constraint(constraint.name, table, columns)
                )
            case sa.ForeignKeyConstraint():
                other, _, key = constraint.elements[0].target_fullname.partition(".")
                self.afterwards.append(
                    lambda: op.create_foreign_key(
                        constraint.name,
                        table,
                        other,
                        constraint.column_keys,
                        [key],
                        ondelete=constraint.ondelete,
                        initially=constraint.initially,
                        deferrable=constraint.deferrable,
                    )
                )


def _add_column(table: str, column: sa.Column[Any]) -> None:
    if column.nullable:
        op.add_column(table, column)
        return
    nothing = _NOTHING_RECORDED.get(f"{table}.{column.name}") or next(
        (value for kind, value in _BY_TYPE if isinstance(column.type, kind)), "0"
    )
    column.server_default = sa.DefaultClause(sa.text(nothing))
    op.add_column(table, column)
    op.alter_column(table, column.name, server_default=None)


# --- What people said -----------------------------------------------------------------------------

_ENDED = "('complete', 'partial', 'blocked', 'cancelled')"
# Whether what happened at {at} has reached the work: its lead has answered since, or it is over.
_REACHED = f"""(j.status IN {_ENDED} OR EXISTS (
    SELECT FROM messages m JOIN strands s ON s.id = m.strand_id
    WHERE m.job_id = j.id AND s.role = 'lead' AND m.role = 'assistant' AND m.created_at > {{at}}))"""


def _number(table: str, order: str) -> None:
    """By job, from 1 on."""
    op.execute(f"""
        UPDATE {table} t SET number = n.number FROM (
            SELECT id, row_number() OVER (PARTITION BY job_id ORDER BY {order}) AS number
            FROM {table}) n
        WHERE n.id = t.id""")


def _instructions(earlier: _Earlier) -> None:
    if earlier.lacked("commands.number"):
        _number("commands", "at, id")
        op.execute("""
            UPDATE commands c SET round = least(j.round, 1 + n.revisions)
            FROM jobs j, (
                SELECT id, count(*) FILTER (WHERE kind = 'revise' AND status <> 'superseded')
                    OVER (PARTITION BY job_id ORDER BY at, id) AS revisions
                FROM commands) n
            WHERE j.id = c.job_id AND n.id = c.id""")
    if earlier.kept_no_rounds:
        op.execute("UPDATE commands SET lines_read_at = applied_at")
        op.execute(f"""
            UPDATE commands c SET seen_at_step = c.applied_at_step FROM jobs j
            WHERE j.id = c.job_id AND {_REACHED.format(at="c.applied_at")}""")


def _questions(earlier: _Earlier) -> None:
    """The job waits for an answer to a question without an assumption, and to no other."""
    if earlier.kept_no_rounds:
        op.execute(f"""
            UPDATE questions q SET seen_at_step = j.step FROM jobs j
            WHERE j.id = q.job_id AND q.answer IS NOT NULL
                AND {_REACHED.format(at="q.answered_at")}""")
    if not earlier.lacked("questions.asked"):
        return
    _number("questions", "asked_at, id")
    op.execute("""
        UPDATE questions SET assumption = '', why = ltrim(why || ' Likely: ' || assumption)
        WHERE blocking AND answer IS NULL AND assumption <> ''""")
    op.execute("""
        UPDATE questions SET assumption = 'Nothing. The work went on without an answer.'
        WHERE NOT blocking AND answer IS NULL AND assumption = ''""")


def _brief() -> None:
    for old, new in (("stated", "read"), ("amended", "written")):
        op.execute(f"UPDATE clauses SET origin = '{new}' WHERE origin = '{old}'")
        # A quotation mark inside a text is written \", so this finds nothing that somebody wrote.
        op.execute(f"""
            UPDATE briefs SET clauses = replace(
                clauses::text, '"origin": "{old}"', '"origin": "{new}"')::jsonb
            WHERE clauses::text LIKE '%"origin": "{old}"%'""")


# --- The work -------------------------------------------------------------------------------------


def _agents(earlier: _Earlier) -> None:
    if earlier.lacked("jobs.rules_version"):  # what has ended keeps the rules it was judged by
        op.execute(f"UPDATE jobs SET rules_version = 1 WHERE status IN {_ENDED}")
    if earlier.kept_no_rounds:
        op.execute("""
            UPDATE jobs j SET routed_seq = s.told_seq FROM strands s
            WHERE s.job_id = j.id AND s.role = 'lead'""")
        for table in ("strands", "notes"):
            op.execute(f"""
                UPDATE {table} t SET round = c.round FROM commands c
                WHERE c.job_id = t.job_id AND c.kind = 'revise' AND c.at = (
                    SELECT max(at) FROM commands
                    WHERE job_id = t.job_id AND kind = 'revise' AND at <= t.created_at)""")
        op.execute(f"""
            UPDATE strands t SET given_at_step = j.step FROM jobs j
            WHERE j.id = t.job_id AND t.role = 'assistant'
                AND {_REACHED.format(at="t.finished_at")}""")
    if earlier.lacked("messages.kind"):
        op.execute("UPDATE messages SET kind = 'result' WHERE role = 'tool'")
        op.execute("UPDATE messages SET kind = 'news' WHERE role = 'user'")
    if earlier.lacked("tool_calls.number"):
        _number("tool_calls", "step, id")
    if earlier.lacked("tool_calls.about"):
        op.execute("""
            UPDATE tool_calls SET about = left(coalesce(
                data ->> 'title', arguments ->> 'query', arguments ->> 'url', ''), 80)""")
    # What an agent wrote down when old messages left its view. Those stay out of it.
    op.execute("UPDATE notes SET kind = 'found' WHERE kind IN ('summary', 'handoff')")


def _material(earlier: _Earlier) -> None:
    if not earlier.lacked("job_files.letter"):
        return
    rows = op.get_bind().execute(
        sa.text("""
            SELECT f.job_id, f.file_id, files.name, jobs.created_at
            FROM job_files f JOIN files ON files.id = f.file_id JOIN jobs ON jobs.id = f.job_id
            ORDER BY f.job_id, files.uploaded_at, files.id""")
    )
    taken: dict[str, set[str]] = defaultdict(set)
    letters: dict[str, int] = defaultdict(int)
    items = []
    for job_id, file_id, name, added_at in rows:
        path, number = name, 2
        while not taken[job_id].isdisjoint(_forms(path)):
            stem, ending = PurePosixPath(name).stem, PurePosixPath(name).suffix
            path, number = f"{stem} ({number}){ending}", number + 1
        taken[job_id] |= _forms(path)
        letters[job_id] += 1
        letter = _letter(letters[job_id])
        items.append(
            {"job": job_id, "file": file_id, "letter": letter, "path": path, "at": added_at}
        )
    if items:
        op.get_bind().execute(
            sa.text("""
                UPDATE job_files SET letter = :letter, path = :path, added_at = :at
                WHERE job_id = :job AND file_id = :file"""),
            items,
        )


def _forms(path: str) -> set[str]:
    """What nothing else in the job may be called. A project also takes the folder it goes to."""
    name = unicodedata.normalize("NFC", path).casefold().strip()
    return {name, name.removesuffix(".zip")}


def _letter(number: int) -> str:
    """ "A" to "Z", then "AA"."""
    before, last = divmod(number - 1, 26)
    return (_letter(before) if before else "") + chr(ord("A") + last)


# --- Rounds ---------------------------------------------------------------------------------------

# From when until when each round was the present one.
_SPAN = """(
    SELECT job_id, number, opened_at,
        lead(opened_at, 1, 'infinity') OVER (PARTITION BY job_id ORDER BY number) AS until
    FROM rounds)"""


def _rounds(earlier: _Earlier) -> None:
    """A round keeps how things stood as it ended. Of the last one that is known, and of those
    before it as much as the rows with a date tell."""
    if earlier.kept_no_rounds:
        _make_rounds()
        op.execute("""
            UPDATE job_budgets b SET round_started_at = r.opened_at, round_from_usd = (
                SELECT coalesce(sum(actual_usd), 0) FROM spend_entries
                WHERE job_id = b.job_id AND at < r.opened_at)
            FROM rounds r JOIN jobs j ON j.id = r.job_id AND j.round = r.number
            WHERE r.job_id = b.job_id AND r.number > 1""")
        op.execute(f"""
            UPDATE rounds r SET materials = coalesce((
                SELECT jsonb_object_agg(f.letter, jsonb_build_object(
                    'use', f.use, 'use_origin', f.use_origin, 'quotable', f.quotable,
                    'show_secrets', f.show_secrets, 'rules', f.rules,
                    'rules_read_at', f.rules_read_at, 'replaced_by', f.replaced_by,
                    'removed_at', f.removed_at))
                FROM job_files f WHERE f.job_id = r.job_id AND f.added_at < span.until), '{{}}')
            FROM {_SPAN} span
            WHERE span.job_id = r.job_id AND span.number = r.number AND r.closed_at IS NOT NULL""")
    if earlier.lacked("rounds.conflicts"):
        op.execute(f"""
            UPDATE rounds r SET conflicts = coalesce((
                SELECT jsonb_agg(to_jsonb(c) ORDER BY c.created_at, c.id)
                FROM conflicts c WHERE c.job_id = r.job_id AND c.created_at < span.until), '[]')
            FROM {_SPAN} span
            WHERE span.job_id = r.job_id AND span.number = r.number AND r.closed_at IS NOT NULL""")


def _make_rounds() -> None:
    op.execute("DELETE FROM rounds")  # at most an empty first one of each job
    op.execute("""
        INSERT INTO rounds (
            job_id, number, command_id, by, status, opened_at, closed_at, model, review_model,
            mode, rules_version, limits, first_step, versions_before, versions_after, clauses,
            answers, locks, facts, choices, materials, checks, conflicts, spent_usd,
            working_seconds)
        SELECT j.id, n.number, c.id, coalesce(c.by, j.requested_by),
            CASE WHEN o.decided_at IS NULL THEN 'open' ELSE 'done' END,
            coalesce(c.at, j.created_at), o.decided_at, j.model, j.review_model,
            j.mode, j.rules_version, j.limits, coalesce(c.applied_at_step + 1, 0), '{}', '{}',
            '[]', '{}', '[]', '{}', '{}', '{}', '[]', '[]', 0, 0
        FROM jobs j CROSS JOIN LATERAL generate_series(1, j.round) AS n (number)
        LEFT JOIN LATERAL (
            SELECT * FROM commands WHERE job_id = j.id AND kind = 'revise' AND round = n.number
                AND status <> 'superseded' AND n.number > 1 ORDER BY number LIMIT 1) c ON true
        LEFT JOIN LATERAL (
            SELECT max(decided_at) AS decided_at FROM outcomes
            WHERE job_id = j.id AND round = n.number) o ON true""")
    op.execute(f"""
        UPDATE rounds r SET
            versions_after = coalesce((
                SELECT jsonb_object_agg(d.id, (
                    SELECT coalesce(max(v.number), 0) FROM deliverable_versions v
                    WHERE v.deliverable_id = d.id AND v.created_at < span.until))
                FROM deliverables d
                WHERE d.job_id = r.job_id AND d.created_at < span.until), '{{}}'),
            clauses = coalesce((
                SELECT jsonb_agg(line || jsonb_build_object('job_id', r.job_id))
                FROM jsonb_array_elements((
                    SELECT b.clauses FROM briefs b
                    WHERE b.job_id = r.job_id AND b.created_at < span.until
                    ORDER BY b.version DESC LIMIT 1)) line), '[]'),
            answers = coalesce((
                SELECT jsonb_object_agg(q.id, jsonb_build_object(
                    'answer', q.answer, 'agreed', q.agreed, 'answered_by', q.answered_by,
                    'answered_at', q.answered_at, 'replaced_by', q.replaced_by,
                    'seen_at_step', q.seen_at_step))
                FROM questions q WHERE q.job_id = r.job_id AND q.asked_at < span.until), '{{}}'),
            locks = coalesce((
                SELECT jsonb_agg(to_jsonb(l) ORDER BY l.id)
                FROM locked_passages l JOIN deliverables d ON d.id = l.deliverable_id
                WHERE d.job_id = r.job_id AND l.created_at < span.until), '[]'),
            checks = coalesce((
                SELECT jsonb_agg(to_jsonb(c) ORDER BY c.id)
                FROM checks c WHERE c.job_id = r.job_id AND span.until = 'infinity'), '[]'),
            spent_usd = (
                SELECT coalesce(sum(actual_usd), 0) FROM spend_entries s
                WHERE s.job_id = r.job_id AND s.at >= span.opened_at AND s.at < span.until),
            working_seconds = (
                SELECT coalesce(sum(extract(epoch FROM next_at - at)), 0) FROM (
                    SELECT at, data ->> 'status' AS status, lead(at) OVER (ORDER BY seq) AS next_at
                    FROM events WHERE job_id = r.job_id AND type = 'job.status') e
                WHERE status = 'running' AND at >= span.opened_at AND at < span.until)
        FROM {_SPAN} span
        WHERE span.job_id = r.job_id AND span.number = r.number AND r.closed_at IS NOT NULL""")
    op.execute("""
        UPDATE rounds r SET versions_before = before.versions_after FROM rounds before
        WHERE before.job_id = r.job_id AND before.number = r.number - 1""")
    op.execute("""
        UPDATE jobs j SET round_worked_from = (
            SELECT coalesce(sum(working_seconds), 0) FROM rounds
            WHERE job_id = j.id AND number < j.round)""")


# --- Outcomes -------------------------------------------------------------------------------------

_HANDED_IN = re.compile(r"The agent said when it handed the work in: “(.*)”", re.DOTALL)
_ONE_MODEL = ("The reviews were made by the same model", "Only the model that did the work has")
_ALWAYS_SO = (  # said of every result of its kind
    "Nobody it is for has tried it.",
    "It was not opened in Safari or Firefox.",
    "No other model checked the answers, only the one that wrote them.",
)
_SENTENCES = ("disclosures", "not_tried", "usual")
_WRONG = {  # in place of findings that only their check understands
    "accessible_basics": "Some people could not read or use the page, for example without a mouse.",
    "answers_hold": "The page marks an answer wrongly.",
    "citations_located": "Something in it rests on words that are not in its source.",
    "citations_support": "It says more than its sources do.",
    "conclusions_follow": "A conclusion in it does not follow from what it rests on.",
    "confidence_has_basis": "It says in per cent how sure something is, without showing why.",
    "conflicts_disclosed": "Sources disagree on something, and the result does not say so.",
    "controls_respond": "A button or field on the page causes an error.",
    "does_not_vouch": "It says of itself that it was checked, which proves nothing.",
    "facts_agree": "The files give different figures for the same thing.",
    "facts_are_cited": "It states something without saying where it is from.",
    "fails_then_passes": "The fault is still there.",
    "figures_match_sources": "A figure in it is not the one in its source.",
    "inputs_drive_results": "The results do not follow when a figure is changed.",
    "interactions_work": "Something on the page does not do what its reader expects.",
    "look_followed": "It does not look like the file you gave.",
    "material_covered": "Not all of your material was read.",
    "media_plays": "The recording has nothing in it.",
    "no_formula_errors": "A formula shows an error instead of a figure.",
    "not_quoted": "It rests on a file that was not to be used as a source.",
    "nothing_broken": "Something that worked before does not work any more.",
    "nothing_left_over": "Something from the example is still in it.",
    "opens_in_browser": "The page does not open cleanly on every screen.",
    "patch_fits": "The change cannot be applied to your file as it is.",
    "quotations_exact": "It quotes words that its source does not have.",
    "rules_followed": "The result breaks one of the rules you gave.",
    "runs_alone": "The page does not open by itself without an error.",
    "sources_allowed": "The result rests on a source that your limits do not allow.",
    "starts_up": "The program does not start.",
    "supplied_files_read": "Not every file you gave was opened.",
    "tables_are_whole": "A table has rows with too many or too few cells.",
    "tests_pass": "The program fails its own tests.",
    "text_not_cut_off": "Some text is cut off by the cell beside it.",
    "totals_recomputed": "Worked out a second time, a figure came out differently.",
    "totals_reconcile": "A total is not the sum of its figures.",
    "untested_parts_named": "Part of the program was never tested, and its notes do not say so.",
}
_NOT_MADE = re.compile(r"(?:so that no longer counts|has not been checked)\.$")
_UNSEEN = re.compile(r" could not be checked(?:, so it may not hold)?\.\s*$")
_BEFORE_THE_FINDING = re.compile(  # the first of these that fits
    r".*?: this was accepted in round \d+\..*?It now says: "
    r"|.*?(?:, is not met| did not pass| could not be checked(?:, so it may not hold)?)\.\s*"
    r"|.*?: ",
    re.DOTALL,
)
_MARKER = re.compile(r"\s*\[\^c\d+\]")
_FIRST_SENTENCE = re.compile(r"(.{25,}?[.!?…][”’\"')]*)\s+(?=[“\"A-Z])", re.DOTALL)


def _outcomes(earlier: _Earlier) -> None:
    if earlier.lacked("outcomes.ended_by"):
        op.execute("""
            UPDATE outcomes o SET
                ended_by = CASE WHEN status = 'cancelled' THEN 'cancelled' ELSE 'handed_in' END,
                sent = ARRAY(SELECT id FROM actions WHERE job_id = o.job_id
                    AND status = 'confirmed' AND finished_at <= o.decided_at ORDER BY id)""")
    if not earlier.lacked("outcomes.said"):
        return
    connection = op.get_bind()
    checks = {
        row.id: (row.runner, row.summary.strip())
        for row in connection.execute(sa.text("SELECT id, runner, summary FROM checks"))
    }
    lines = {
        row.id: row.text for row in connection.execute(sa.text("SELECT id, text FROM clauses"))
    }
    outcomes = sa.table(
        "outcomes",
        *(sa.column(name, sa.Text()) for name in ("id", "said")),
        sa.column("gaps", postgresql.JSONB()),
        *(sa.column(name, postgresql.ARRAY(sa.Text())) for name in _SENTENCES),
    )
    for row in connection.execute(sa.select(outcomes)).all():
        said = [found[1] for each in row.disclosures if (found := _HANDED_IN.fullmatch(each))]
        alone = [each for each in row.disclosures if each.startswith(_ONE_MODEL)]
        values = {
            "gaps": [_gap(each, checks, lines) for each in row.gaps],
            "said": " ".join(said),
            "disclosures": [
                each
                for each in row.disclosures
                if each not in alone and not _HANDED_IN.fullmatch(each)
            ],
            "not_tried": [each for each in row.not_tried if each not in _ALWAYS_SO],
            "usual": [*(each for each in row.not_tried if each in _ALWAYS_SO), *alone],
        }
        connection.execute(sa.update(outcomes).where(outcomes.c.id == row.id).values(values))


def _gap(
    gap: dict[str, Any], checks: dict[str, tuple[str, str]], lines: dict[str, str]
) -> dict[str, Any]:
    """`text` was exact and named the check. Now it is what somebody decides by."""
    text, check_id = gap["text"], gap.get("check_id")
    gap = gap | {"finding": text}
    if check_id is None or gap.get("also"):  # a sentence for whoever decides already
        return gap
    runner, summary = checks.get(check_id, ("", ""))
    line = lines.get(gap.get("clause_id") or "", "")
    if f"“{line}”" not in text:  # it was changed since
        line = ""
    about, words = _parted(text, summary, text.find(line) + len(line))
    if not words and _NOT_MADE.search(about):
        return gap | {"to_do": "Check it again."}
    if unseen := _UNSEEN.search(about):
        what = f"whether “{line}” is met" if line else f"this: {about[: unseen.start()]}"
        return gap | {
            "text": f"Nobody could check {what}.",
            "to_do": "Look at it yourself, and accept it if it is right.",
        }
    words = _MARKER.sub("", " ".join(words.split()))
    if first := _FIRST_SENTENCE.match(words):
        words = first[1]
    if line:
        text = f"“{line}” is not met: {words}" if words else f"“{line}” is not met."
    else:
        text = _WRONG.get(runner) or words or text
    return gap | {"text": text, "to_do": "Tell Dobby to correct it, or accept it as it is."}


def _parted(text: str, summary: str, start: int) -> tuple[str, str]:
    """What was looked at and how it stood, and what was found. `summary` is what the check says
    today. In an earlier round that can have been something else, and is looked for from `start`,
    after the words of the requirement."""
    if summary and text.endswith(summary):
        return text.removesuffix(summary), summary
    if _NOT_MADE.search(text) or not (before := _BEFORE_THE_FINDING.match(text, start)):
        return text, ""
    return text[: before.end()], text[before.end() :]


# --- What outlives the jobs -----------------------------------------------------------------------

_FOR = """{of}.text || CASE
    WHEN lower(trim({of}.applies_to)) IN ('', 'all', 'always', 'any', 'anything', 'everything',
        'every job', 'all jobs') THEN ''
    ELSE ' (for: ' || {of}.applies_to || ')' END"""


def _kept_sentences(earlier: _Earlier) -> None:
    """Memories were the first form of these. What was only proposed is a suggestion now, and a
    person's own proposal is theirs until they offer it to everybody."""
    if "memories" not in earlier.columns:
        return
    text, about = _FOR.format(of="m"), "CASE m.kind WHEN 'method' THEN 'method' ELSE 'result' END"
    op.execute(f"""
        INSERT INTO kept (id, person_id, by, text, about, kinds, offered, suggested_by, job_id,
            evidence, version, last_used_at, created_at, updated_at)
        SELECT m.id, coalesce(m.person_id, CASE WHEN m.status = 'candidate' THEN p.id END),
            coalesce(p.name, v.author),
            {text} || coalesce(to_char(m.expires_at, ' "(until "FMDD FMMonth YYYY")"'), ''),
            {about}, '{{}}', false, m.proposed_by, m.job_id, m.evidence, m.version,
            (SELECT max(at) FROM memory_uses WHERE memory_id = m.id), m.created_at, m.updated_at
        FROM memories m
        JOIN memory_versions v ON v.memory_id = m.id AND v.version = m.version
        LEFT JOIN LATERAL (
            SELECT id, name FROM people
            WHERE id = m.person_id OR (m.person_id IS NULL AND name = v.author) LIMIT 1) p ON true
        WHERE (m.expires_at IS NULL OR m.expires_at > now()) AND (
            m.status = 'active'
            OR (m.status = 'candidate' AND m.origin = 'person' AND p.id IS NOT NULL))""")
    op.execute(f"""
        INSERT INTO kept_versions (kept_id, version, text, about, kinds, author, created_at)
        SELECT k.id, v.version, {_FOR.format(of="v")}, k.about, '{{}}', v.author, v.created_at
        FROM memory_versions v JOIN kept k ON k.id = v.memory_id""")
    op.execute(f"""
        INSERT INTO kept_uses (kept_id, job_id, text, by, at)
        SELECT k.id, u.job_id, {_FOR.format(of="v")},
            CASE WHEN k.person_id IS NULL THEN '' ELSE k.by END, u.at
        FROM memory_uses u JOIN kept k ON k.id = u.memory_id
        JOIN memory_versions v ON v.memory_id = u.memory_id AND v.version = u.version""")
    op.execute(f"""
        INSERT INTO suggestions (id, person_id, job_id, text, about, kinds, words, made_by,
            refused, at)
        SELECT DISTINCT ON (m.job_id) m.id, j.requested_by_id, m.job_id, {text}, {about}, '{{}}',
            m.evidence, m.proposed_by, false, m.created_at
        FROM memories m JOIN jobs j ON j.id = m.job_id
        WHERE m.status = 'candidate' AND m.origin = 'job' AND j.requested_by_id IS NOT NULL
        ORDER BY m.job_id, m.created_at DESC, m.id""")


def _the_rest(earlier: _Earlier) -> None:
    if earlier.lacked("conflicts.settled_by"):
        op.execute("UPDATE conflicts SET settled_by = 'agent' WHERE resolved")
    if earlier.lacked("models.named"):  # its gateway never described it, so a person gave the name
        op.execute("UPDATE models SET named = NOT listed AND raw = '{}'")
    # Settings that are gone. The code refuses a field that it does not know.
    for table in ("jobs", "rounds", "standing_work"):
        op.execute(f"UPDATE {table} SET limits = limits - 'model_locked'")
    op.execute("""
        UPDATE jobs SET brief_limits = jsonb_path_query_array(
            brief_limits, '$[*] ? (@.field != "model_locked")')
        WHERE brief_limits @> '[{"field": "model_locked"}]'""")
    op.execute("""
        UPDATE settings SET data = data - 'small_model' #- '{defaults,model_locked}'""")


def _drop_what_is_gone(earlier: _Earlier) -> None:
    for table, column in (
        ("jobs", "can_affect_outside"),  # every action counts as one
        ("looks", "pictures"),
        ("messages", "superseded"),
        ("questions", "blocking"),
    ):
        if column in earlier.columns.get(table, ()):
            op.drop_column(table, column)
    op.execute("DROP INDEX IF EXISTS ix_questions_job_id")
    for table in ("memory_uses", "memory_versions", "memories", "notices"):
        if table in earlier.columns:
            op.drop_table(table)
