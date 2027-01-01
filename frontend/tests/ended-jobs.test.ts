import { describe, expect, test } from "vitest";
import { endedJobs } from "../fixtures/jobs/digest.ts";
import { heldOut } from "../fixtures/jobs/held-out.ts";
import { jobs } from "../fixtures/jobs/index.ts";

// The page is built against these, so they have to keep what the server promises.

describe.each(endedJobs.map((each) => [each.detail.id, each] as const))("%s", (_, { detail }) => {
  const { asks, still_to_do, look_at, minor } = detail.outcome!.digest;

  test("accounts for every open finding once", () => {
    const covered = [...asks, ...still_to_do, ...look_at, ...minor].flatMap((each) => each.covers);
    const open = [
      ...detail.checks.filter((each) => each.status !== "passed").map((each) => `check:${each.id}`),
      ...detail.conflicts.map((each) => `conflict:${each.id}`),
      ...detail.questions.map((each) => `question:${each.id}`),
      ...detail.actions.map((each) => `action:${each.id}`),
    ];
    expect(covered.filter((each) => !each.startsWith("told:")).toSorted()).toEqual(open.toSorted());
    expect(new Set(covered).size).toBe(covered.length);
    // A guess is no finding. The statements that rest on it are marked in the work.
    const told = detail.outcome!.disclosures.filter((each) => !each.startsWith("Dobby assumed: ") || each.includes("only background"));
    expect(covered.filter((each) => each.startsWith("told:"))).toHaveLength(told.length);
    expect(asks.length + still_to_do.length === 0).toBe(detail.status === "complete");
  });
});

describe.each([...endedJobs, ...heldOut].map((each) => [each.detail.id, each] as const))("%s", (_, { detail, contents }) => {
  const { asks, still_to_do, look_at } = detail.outcome!.digest;

  test("points at what is there", () => {
    const spots = [...asks, ...still_to_do].flatMap((each) => each.spots).concat(look_at.flatMap((each) => each.spot ?? []));
    const texts = spots.map((spot) => contents.find((each) => each.deliverable_id === spot.deliverable_id && each.version === spot.version));
    expect(texts).not.toContain(undefined);
    const found = spots.map((spot, at) => (spot.kind === "words" ? texts[at]?.text?.slice(spot.text_start!, spot.text_end!) : spot.words));
    expect(found).toEqual(spots.map((spot) => spot.words));
    for (const { answers, spots: own } of asks) for (const { shows } of answers) for (const { spot } of shows) expect(own[spot]).toBeDefined();
    const known = new Set(detail.brief.clauses.map((each) => each.id));
    for (const id of [...asks, ...still_to_do].flatMap((each) => each.clause_ids)) expect(known).toContain(id);
  });
});

test("the line under a partial job is the first thing that is missing", () => {
  const partial = [...jobs, ...endedJobs].map(({ detail }) => detail).filter(({ status, outcome }) => status === "partial" && outcome!.gaps.length > 0);
  expect(partial.length).toBeGreaterThan(5);
  for (const { headline, outcome } of partial) {
    expect(outcome!.headline).toBe(headline);
    expect(headline.length).toBeLessThanOrEqual(240);
    expect(outcome!.gaps[0]!.text.startsWith(headline.replace(/…$/, ""))).toBe(true);
  }
});
