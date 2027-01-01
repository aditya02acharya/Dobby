"""What earlier versions of the migration 0001 made, said as the differences from the next one.

0001 used to be changed in place. This leads from the present tables, without what later migrations
add, back to any of its earlier forms.
"""

from collections.abc import Iterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

_REFERS = "DEFERRABLE INITIALLY DEFERRED"
_MEMORIES = (
    f"""CREATE TABLE memories (
        id text CONSTRAINT pk_memories PRIMARY KEY, kind varchar(40) NOT NULL,
        status varchar(40) NOT NULL, text text NOT NULL, applies_to text NOT NULL,
        origin text NOT NULL, proposed_by text NOT NULL, evidence text NOT NULL,
        person_id text REFERENCES people ON DELETE CASCADE {_REFERS},
        job_id text REFERENCES jobs ON DELETE SET NULL {_REFERS},
        version integer NOT NULL, expires_at timestamptz, created_at timestamptz NOT NULL,
        updated_at timestamptz NOT NULL)""",
    f"""CREATE TABLE memory_versions (
        memory_id text REFERENCES memories ON DELETE CASCADE {_REFERS}, version integer,
        status varchar(40) NOT NULL, text text NOT NULL, applies_to text NOT NULL,
        author text NOT NULL, created_at timestamptz NOT NULL, PRIMARY KEY (memory_id, version))""",
    f"""CREATE TABLE memory_uses (
        memory_id text REFERENCES memories ON DELETE CASCADE {_REFERS},
        job_id text REFERENCES jobs ON DELETE CASCADE {_REFERS}, version integer NOT NULL,
        helped boolean, at timestamptz NOT NULL, PRIMARY KEY (memory_id, job_id))""",
    "ALTER TABLE looks ADD pictures text[] NOT NULL",
)
_NOTICES = (
    f"""CREATE TABLE notices (
        id text PRIMARY KEY, text text NOT NULL, dedupe_key text, at timestamptz NOT NULL,
        read_at timestamptz, person_id text NOT NULL REFERENCES people ON DELETE CASCADE {_REFERS},
        job_id text REFERENCES jobs ON DELETE CASCADE {_REFERS},
        standing_id text REFERENCES standing_work ON DELETE CASCADE {_REFERS},
        UNIQUE (person_id, dedupe_key))""",
    "ALTER TABLE questions ADD blocking boolean NOT NULL",
    "ALTER TABLE jobs ADD can_affect_outside boolean NOT NULL",
    "CREATE INDEX ix_questions_job_id ON questions (job_id)",
)

_FEWER_INDEXES = (
    "DROP INDEX ix_actions_replaces_id, ix_actions_strand_id, ix_checks_clause_id,"
    " ix_checks_deliverable_id, ix_claims_strand_id, ix_events_job_id_type_seq,"
    " ix_facts_claim_id, ix_tool_calls_action_id, ix_verdicts_outcome_id",
)

# The newest first: each commit with the tables and columns that it did not have yet, and with what
# it still had.
_STEPS = (
    (
        "a0d373d",  # what 0002 leaves
        "ask_answers",
        "checks: about other_reading own_fault spots; deliverables: same_as used beside;"
        "outcomes: digest digest_basis; trigger_deliveries: news",
        (),
    ),
    ("79ea07c", "", "models: named; rounds: conflicts", ()),
    (
        "923f876",  # and 191f99f
        "choices",
        "checks: plain to_do; jobs: to_choose; outcomes: said usual; rounds: choices;"
        "tool_calls: about",
        ("ALTER TABLE messages ADD superseded boolean NOT NULL",),
    ),
    (
        "2bfd14f",
        "kept_uses kept_versions kept suggestions",
        "checks: lacks; clauses: kept_by; commands: keep; jobs: trouble_with; trials: kinds;"
        "rounds: facts materials mode rules_version; sources: asked read_again_at",
        _MEMORIES,
    ),
    (
        "ffb850a",
        "cuts installation rounds",
        "checks: accepted_finding accepted_in judged_again objection; claims: guesses;"
        "clauses: changed_by changes command_id round why words;"
        "commands: covered_by lines_read_at number releases round seen_at_step strand_id"
        " withdrawn_at withdrawn_by;"
        "conflicts: settled_by; job_budgets: closing_usd round_from_usd round_started_at;"
        "jobs: closing_steps round_worked_from routed_seq trouble_since; messages: kind;"
        "models: working_tokens; notes: refs round settled_at; outcomes: ended_by guesses sent;"
        "questions: agreed asked changes clause_id number replaced_by seen_at_step;"
        "standing_work: answers paused_at; tool_calls: number;"
        "strands: facts given_at_step kept let_go lines materials round sources",
        _NOTICES,
    ),
    (
        "f5226ea",
        "looks material_parts reproductions",
        "checks: not_tried shows; commands: materials_added places;"
        "deliverable_versions: changes_at changes_sha256 patch_sha256;"
        "deliverables: base_file_id covers_file_ids look_file_id repairs;"
        "files: origin receipt untrusted; jobs: rules_version; outcomes: not_tried shown;"
        "job_files: added_at command_id group letter path quotable removed_at replaced_by rules"
        " rules_read_at show_secrets use use_origin work_patch_sha256; sources: member",
        (),
    ),
    (
        "d0dde87",
        "known_addresses",
        "gateways: renewal_detail renewed_at renewed_for sealed_parts secret_headers sign_in;"
        "jobs: outages delete_when_ended_by; trials: planned",
        _FEWER_INDEXES,
    ),
)
COMMITS = tuple(commit for commit, *_ in _STEPS)


async def go_back(connection: AsyncConnection, commit: str) -> None:
    """Make an empty database look as if 0001 had been applied at `commit`."""
    for statement in _statements(commit):
        await connection.execute(text(statement))
    await connection.execute(text("UPDATE alembic_version SET version_num = '0001'"))


def _statements(commit: str) -> Iterator[str]:
    for each, tables, columns, had in _STEPS:
        yield from (f"DROP TABLE {table}" for table in tables.split())
        for of_table in filter(None, columns.split(";")):
            table, _, names = of_table.partition(":")
            yield from (f'ALTER TABLE {table} DROP "{name}"' for name in names.split())
        yield from had
        if each == commit:
            return
