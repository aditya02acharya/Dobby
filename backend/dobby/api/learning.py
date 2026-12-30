"""What the records say about results, and which prompts are in use."""

from fastapi import APIRouter

from dobby.contract import LearningReport, PromptActivate, PromptVersion

from .dependencies import CurrentPerson, Owner, ServicesDep

router = APIRouter(tags=["learning"])


@router.get("/learning")
async def read_report(services: ServicesDep, _: CurrentPerson) -> LearningReport:
    return await services.learning_reports.current()


@router.get("/prompts")
async def list_prompts(services: ServicesDep, _: CurrentPerson) -> list[PromptVersion]:
    return await services.prompts.versions()


@router.post("/prompts/{name}/activate")
async def activate_prompt(
    name: str, wanted: PromptActivate, services: ServicesDep, owner: Owner
) -> list[PromptVersion]:
    await services.prompts.activate(name, wanted.version, model=wanted.model, by=owner.name)
    return [prompt for prompt in await services.prompts.versions() if prompt.name == name]
