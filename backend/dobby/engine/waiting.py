"""What only a person can move on: a question with nothing to assume, or an open approval."""

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ActionStatus
from dobby.jobs.brief import awaits_answer
from dobby.store.tables import ActionRow

from .kit import Hold
from .timekeeping import wait_for_person


async def wait_for_decisions(hold: Hold) -> bool:
    """Stop until people have decided what is open. False when there is nothing to wait for."""
    async with hold.kit.database.session() as session:
        question = await awaits_answer(session, hold.job_id)
        approval = await has_open_approval(session, hold.job_id)
    if question:
        return await wait_for_person(
            hold,
            "question",
            "Waiting for your answer",
            lambda session: awaits_answer(session, hold.job_id),
        )
    if approval:
        return await wait_for_person(
            hold,
            "approval",
            "Waiting for your approval",
            lambda session: has_open_approval(session, hold.job_id),
        )
    return False


async def carry_out_what_was_approved(hold: Hold) -> None:
    for action_id in await hold.kit.actions.ready(hold.job_id):
        await hold.say("Carrying out what was approved")
        await hold.kit.actions.run(action_id)


async def has_open_approval(session: AsyncSession, job_id: str) -> bool:
    proposed = exists().where(ActionRow.job_id == job_id, ActionRow.status == ActionStatus.PROPOSED)
    return bool(await session.scalar(select(proposed)))
