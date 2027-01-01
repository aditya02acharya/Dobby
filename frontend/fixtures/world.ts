import type { Desk, Gateway, Kept, ModelInfo, Session } from "../src/api/contract.ts";
import type { JobFixture } from "./build.ts";
import { card } from "./build.ts";
import { at } from "./clock.ts";
import { deskOf, emptyDesk } from "./desk.ts";
import { decisionJobs } from "./jobs/decisions.ts";
import { endedJobs } from "./jobs/digest.ts";
import { heldOut } from "./jobs/held-out.ts";
import { approvals } from "./jobs/approvals.ts";
import { courses } from "./jobs/courses.ts";
import { forms } from "./jobs/forms.ts";
import { jobs } from "./jobs/index.ts";
import { attentionOf, standingJobs } from "./jobs/standing.ts";
import { emptyReport, kept, keptVersions, prompts, promptTrials, report } from "./learning.ts";
import { brokenSystem, companyGateways, connections, demoGateway, demoModel, gateways, models, people, session, settings, signedOut, system } from "./setup.ts";
import { standing } from "./standing.ts";

export const SCENARIOS = {
  usual: "A morning in the middle of things",
  decisions: "Every kind of decision waits at once",
  viewer: "Somebody who may look but not start jobs",
  quiet: "Set up, but nothing has been asked of Dobby yet",
  "first-run": "Nothing is set up",
  demo: "The demonstration gateway",
  company: "Gateways of a company, signed in to with Microsoft Entra ID",
  "signed-out": "Several people use Dobby and nobody is signed in",
  approvals: "One job with an action of every kind and in every state",
  courses: "Jobs with a way to look back on, for How it went",
  forms: "Small questions with an answer in each form: words to send, a page, paper, a picture, a file",
  ended: "Six jobs that ended, with what each asks of a person",
  "held-out": "Eleven more endings, which nobody who builds the page or writes prompts may look at",
  standing: "Jobs at every moment before their end, from the records of real ones",
  broken: "The worker and the sandbox have stopped",
  offline: "Pages load, but the event stream does not answer",
} as const;

export type Scenario = keyof typeof SCENARIOS;

const usual = { jobs, kept, keptVersions, prompts, promptTrials, report, connections, gateways, models, people, session, settings, standing, system };

/** Everything the fixture server knows. Requests that change something change this copy only. */
export type World = Omit<typeof usual, "jobs" | "session" | "gateways" | "kept" | "models"> & {
  scenario: Scenario;
  jobs: JobFixture[];
  session: Session;
  gateways: Gateway[];
  kept: Kept[];
  models: ModelInfo[];
  seen: boolean;
};

export function newWorld(scenario: Scenario): World {
  const world: World = { ...structuredClone({ ...usual, jobs: [...jobs] }), scenario, seen: false };
  const alone = { people: people.slice(0, 1).map((person) => ({ ...person, has_passcode: false })) };
  const empty = { jobs: [], standing: [], kept: [], report: emptyReport, connections: [], ...alone, session: { person: alone.people[0]!, needs_sign_in: false } };
  switch (scenario) {
    case "quiet":
      return { ...world, ...empty };
    case "first-run":
      return { ...world, ...empty, gateways: [], models: [], settings: { ...world.settings, default_model: null, review_model: null } };
    case "demo":
      return { ...world, ...empty, gateways: [demoGateway], models: [demoModel], settings: { ...world.settings, default_model: demoModel.ref, review_model: null } };
    case "company":
      return { ...world, gateways: [...world.gateways.slice(0, 1), ...structuredClone(companyGateways)] };
    case "approvals":
      return { ...world, jobs: [structuredClone(approvals)] };
    case "courses":
      return { ...world, jobs: structuredClone([...courses]) };
    case "forms":
      return { ...world, jobs: structuredClone([...forms]) };
    case "ended":
      return { ...world, jobs: structuredClone([...endedJobs]) };
    case "standing":
      return { ...world, jobs: structuredClone([...standingJobs]) };
    case "held-out":
      return { ...world, jobs: structuredClone([...heldOut]) };
    case "decisions":
      return { ...world, jobs: [...structuredClone(Object.values(decisionJobs)), ...world.jobs] };
    case "viewer":
      return { ...world, session: { person: people[2]!, needs_sign_in: false } };
    case "broken":
      return { ...world, system: brokenSystem };
    case "signed-out":
      return { ...world, session: signedOut };
    default:
      return world;
  }
}

/** Worlds that begin without the story, so that only what is started in them shows up. */
const BLANK: ReadonlySet<Scenario> = new Set(["quiet", "first-run", "demo"]);

export function deskIn(world: World): Desk {
  const model = world.models.find((each) => each.ref === world.settings.default_model && each.enabled);
  const setUp = {
    ready: model !== undefined,
    demo: world.gateways.some((each) => each.is_demo && each.id === model?.gateway_id),
    day_limit_usd: world.settings.organisation.max_day_usd,
    stopped_since: world.scenario === "broken" ? at("10:26") : null,
  };
  const told = world.scenario === "standing" ? { attention: world.jobs.flatMap(({ detail }) => attentionOf(detail)) } : {};
  const viewer = world.session.person?.role === "viewer";
  if (!BLANK.has(world.scenario)) return { ...deskOf(world), ...told, ...setUp, ...(viewer && { attention: [] }) };
  // Whatever was started here, without the story of the other jobs.
  return { ...emptyDesk, ...setUp, running: world.jobs.map(({ detail }) => card(detail)) };
}
