import { randomUUID } from "node:crypto";
import type { IncomingMessage, ServerResponse } from "node:http";
import type { Connect, Plugin } from "vite";
import { moved, STORY_NOW } from "./clock.ts";
import type { Raw, Request } from "./routes.ts";
import { Refusal } from "./refusal.ts";
import { routes } from "./routes.ts";
import type { Scenario, World } from "./world.ts";
import { newWorld, SCENARIOS } from "./world.ts";

// Answers /api from the fixtures. Each browser has a world of its own, named by a cookie, so that
// tests can run side by side. `/__scenario/<name>` starts a new one.

const COOKIE = "dobby-fixture";
const SIZE_LIMIT = 260_000_000;

interface Run {
  world: World;
  /** Milliseconds from the story's time to the reader's. */
  shift: number;
  seq: number;
  streams: Set<ServerResponse>;
}

const runs = new Map<string, Run>();

function newRun(scenario: Scenario, fixed: boolean): Run {
  return { world: newWorld(scenario), shift: fixed ? 0 : Date.now() - Date.parse(STORY_NOW), seq: 0, streams: new Set() };
}

function runFor(request: IncomingMessage): Run {
  const id = new RegExp(`${COOKIE}=([^;]+)`).exec(request.headers.cookie ?? "")?.[1] ?? "usual";
  let run = runs.get(id);
  // After a restart the cookie still says which scenario it was.
  const [scenario = "usual", clock] = id.split(".");
  if (!run) runs.set(id, (run = newRun(scenario in SCENARIOS ? (scenario as Scenario) : "usual", clock === "fixed")));
  return run;
}

function start(url: URL, response: ServerResponse): void {
  const scenario = url.pathname.split("/")[2] ?? "";
  if (!(scenario in SCENARIOS)) {
    const list = Object.entries(SCENARIOS).map(([name, words]) => `/__scenario/${name}\n    ${words}`);
    response.writeHead(404, { "content-type": "text/plain; charset=utf-8" }).end(list.join("\n"));
    return;
  }
  const fixed = url.searchParams.get("clock") === "fixed";
  const id = `${scenario}.${fixed ? "fixed" : "moving"}.${randomUUID()}`;
  runs.set(id, newRun(scenario as Scenario, fixed));
  response.writeHead(302, { "set-cookie": `${COOKIE}=${id}; Path=/; SameSite=Lax`, location: url.searchParams.get("to") ?? "/" }).end();
}

async function readBody(request: IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of request as AsyncIterable<Buffer>) {
    size += chunk.length;
    if (size > SIZE_LIMIT) throw new Refusal(413, "too_large", "This file is too large.");
    chunks.push(chunk);
  }
  const body = Buffer.concat(chunks);
  if (request.headers["content-type"] === "application/octet-stream") return body;
  if (request.headers["content-type"]?.startsWith("multipart/")) {
    const name = /filename="([^"]*)"/.exec(body.toString("latin1", 0, 2_000))?.[1] ?? "file";
    return { name: Buffer.from(name, "latin1").toString("utf8"), size };
  }
  return size > 0 ? (JSON.parse(body.toString("utf8")) as unknown) : undefined;
}

const patterns = Object.entries(routes).map(([route, answerTo]) => {
  const [method = "", path = ""] = route.split(" ");
  const pattern = path.replace(/\/\*$/, "(?:/(?<rest>.*))?").replace(/:(\w+)/g, "(?<$1>[^/]+)");
  return { method, pattern: new RegExp(`^${pattern}$`), answerTo };
});

function follow(run: Run, request: IncomingMessage, response: ServerResponse): void {
  if (run.world.scenario === "offline") throw new Refusal(503, "unavailable", "The database does not answer.");
  response.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache", "x-accel-buffering": "no" });
  response.write(`event: ready\nid: ${run.seq}\ndata: {}\n\n`);
  run.streams.add(response);
  const drafts = run.world.jobs.flatMap(({ detail, drafting }) => (drafting ? [{ job: detail.id, ...drafting }] : []));
  // With a fixed clock the text stands still, so that pictures of it can be compared.
  let words = run.shift === 0 ? Number.POSITIVE_INFINITY : 12;
  const write = () => {
    for (const { job, deliverableId, text } of drafts) {
      const written = text.split(" ").slice(0, words).join(" ");
      const live = { job_id: job, kind: "draft", data: { strand_id: "st_lead", deliverable_id: deliverableId, text: written } };
      response.write(`event: live\ndata: ${JSON.stringify(live)}\n\n`);
    }
    words += 1;
  };
  write();
  const timer = run.shift === 0 ? undefined : setInterval(write, 350);
  request.on("close", () => {
    clearInterval(timer);
    run.streams.delete(response);
  });
}

function isRaw(answer: unknown): answer is Raw {
  return typeof answer === "object" && answer !== null && "raw" in answer;
}

const storyBody = (body: unknown, shift: number) => (Buffer.isBuffer(body) ? body : moved(body, shift));

async function reply(run: Run, url: URL, request: IncomingMessage, response: ServerResponse): Promise<void> {
  const path = url.pathname.slice("/api".length);
  const method = request.method ?? "GET";
  if (path === "/events") return follow(run, request, response);
  const now = () => new Date(Date.now() - run.shift);
  const tell: Request["tell"] = (type, job, data = {}) => {
    run.seq += 1;
    const event = { seq: run.seq, job_id: job, type, actor: "system", at: new Date().toISOString(), data };
    for (const stream of run.streams) stream.write(`id: ${run.seq}\ndata: ${JSON.stringify(event)}\n\n`);
  };
  for (const route of patterns) {
    const match = route.method === method ? route.pattern.exec(path) : null;
    if (!match) continue;
    const params = Object.fromEntries(Object.entries(match.groups ?? {}).map(([name, value]) => [name === "rest" ? "*" : name, decodeURIComponent(value ?? "")]));
    if (run.world.session.needs_sign_in && !path.startsWith("/session")) throw new Refusal(401, "sign_in_required", "Sign in to go on.");
    const result = route.answerTo({
      world: run.world,
      params,
      query: url.searchParams,
      body: storyBody(await readBody(request), -run.shift),
      now: run.shift === 0 ? STORY_NOW : now().toISOString(),
      tell,
      later: (milliseconds, act) => setTimeout(act, milliseconds),
    });
    if (isRaw(result)) response.writeHead(200, { "content-type": `${result.type}; charset=utf-8`, ...result.headers }).end(result.raw);
    else if (result === undefined) response.writeHead(204).end();
    else response.writeHead(method === "POST" ? 201 : 200, { "content-type": "application/json" }).end(JSON.stringify(moved(result, run.shift)));
    return;
  }
  throw new Refusal(404, "not_found", `The fixtures have no answer for ${method} /api${path}.`);
}

const middleware: Connect.NextHandleFunction = (request, response, next) => {
  const url = new URL(request.url ?? "/", "http://fixtures");
  if (url.pathname.startsWith("/__scenario")) return start(url, response);
  if (!url.pathname.startsWith("/api/")) return next();
  reply(runFor(request), url, request, response).catch((error: unknown) => {
    const { status, code, message } = error instanceof Refusal ? error : { status: 500, code: "error", message: String(error) };
    if (!(error instanceof Refusal)) console.error(error);
    response.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify({ error: { code, message, detail: {} } }));
  });
};

/** For the development server, and for a preview of the built app. */
export function fixtureServer(): Plugin {
  return {
    name: "dobby-fixtures",
    configureServer: (server) => void server.middlewares.use(middleware),
    configurePreviewServer: (server) => void server.middlewares.use(middleware),
  };
}
