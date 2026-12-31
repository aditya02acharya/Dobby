import { QueryClient } from "@tanstack/react-query";
import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { JobDetail, Strand } from "@/api/contract";
import { keys } from "@/api/keys";
import { rangesOf } from "@/lib/words";
import { namedIn } from "@/views/job/assistants/atWork";
import { opensWith, partsOf, toldWords } from "@/views/job/gaps";
import { asItWas, whyThen } from "@/views/job/rounds/asItWas";
import { chargers } from "../fixtures/jobs/rounds.ts";
import { roundOf } from "../fixtures/rounds.ts";

describe("a round as it was", () => {
  it("is not read again when something happens in the job", async () => {
    const client = new QueryClient();
    client.setQueryData(keys.round("job_1", 7), {});
    await client.invalidateQueries({ queryKey: keys.job("job_1") });
    expect(client.getQueryState(keys.round("job_1", 7))?.isInvalidated).toBe(false);
  });

  const first = asItWas(chargers.detail, roundOf(chargers.detail, 1));

  it("has nothing in it that came later", () => {
    expect(first.brief.clauses.map(({ number }) => number)).toEqual([1, 2]);
    expect(first.brief.clauses[1]!.changed_by).toEqual([]);
    expect(first.deliverables[0]!.current_version).toBe(1);
    expect(first.deliverables[0]!.versions).toHaveLength(1);
    expect(first.materials).toEqual([]);
    expect(first.sources.map(({ number }) => number)).toEqual([1]);
    expect(first.claims.map(({ number }) => number)).toEqual([1, 2]);
    expect(first).toMatchObject({ status: "complete", round: 1, strands: [], commands: [], needs: 0 });
  });

  it("has the choice as it was weighed then", () => {
    const weighed = { id: "ch_1" } as JobDetail["choices"][number];
    expect(asItWas({ ...chargers.detail, choices: [weighed] }, { ...roundOf(chargers.detail, 1), choices: [] }).choices).toEqual([]);
  });

  it("says why from what it kept, because the record is the one of now", () => {
    const why = whyThen(first, { ref: "l2", title: "" }, first.brief.clauses[1]!.id, (model) => model);
    expect(why.rests_on[0]!.text).toBe("In English, at most 2 pages.");
    expect(JSON.stringify(why)).not.toContain("French");
  });

  it("does not call a check failed that nobody could make", () => {
    const check = { ...first.checks[0]!, name: "It opens", summary: "" };
    const checked = (status: typeof check.status) => whyThen(first, { ref: check.id, title: "", check: { ...check, status } }, undefined, (model) => model).checked;
    expect(checked("could_not_run")).toBe("It opens: this could not be checked.");
    expect(checked("stale")).toBe("It opens: nobody checked this.");
    expect(checked("failed")).toBe("It opens: this did not pass.");
  });
});

describe("the sentence of a gap", () => {
  it("is cut at the verbs that a person can press", () => {
    expect(partsOf("Tell Dobby to correct the total, or accept it.")).toEqual([
      { words: "Tell Dobby", verb: "tell" },
      { words: " to correct the total, or " },
      { words: "accept it", verb: "accept" },
      { words: "." },
    ]);
    expect(partsOf("Give it a password in Setup.")).toEqual([{ words: "Give it a password in Setup." }]);
    expect(partsOf("Check it again.")[0]).toEqual({ words: "Check it again", verb: "again" });
  });

  it("has a button for every way to accept that the server words", () => {
    const folder = "../backend/dobby/checks"; // tests run in `frontend/`
    const sources = readdirSync(folder, { recursive: true, encoding: "utf8" }).filter((name) => name.endsWith(".py"));
    const sentences = sources.flatMap((name) => readFileSync(`${folder}/${name}`, "utf8").match(/"[^"\n]*\baccept [^"\n]*\."/gi) ?? []);
    expect(sentences.length).toBeGreaterThan(40);
    const cut = sentences.filter((sentence) => {
      const parts = partsOf(sentence.slice(1, -1));
      const at = parts.findIndex(({ verb }) => verb === "accept");
      return at === -1 || !/^(?:\.| (?:as|if|it|again|without)\b)/.test(parts[at + 1]?.words ?? "");
    });
    expect(cut).toEqual([]);
  });

  it("gives the words that Dobby is told", () => {
    expect(toldWords("Tell Dobby to correct the total, or accept it.")).toBe("Correct the total.");
    expect(toldWords("Tell Dobby to use formulas or accept it as it is.")).toBe("Use formulas.");
    expect(toldWords("Tell Dobby to add the price, date and 5.2 % tax, or accept it.")).toBe("Add the price, date and 5.2 % tax.");
    expect(toldWords("Check it again.")).toBe("");
  });

  it("is not repeated under a headline that begins with it", () => {
    expect(opensWith("The total is wrong, and 2 more things are open.", { text: "The total is wrong." })).toBe(true);
    expect(opensWith("The total is wrong.", { text: "Another one." })).toBe(false);
  });
});

it("joins the numbers of lines that follow each other", () => {
  expect(rangesOf([1, 2, 3, 4, 7])).toBe("1–4, 7");
  expect(rangesOf([1, 2])).toBe("1, 2");
});

it("finds the one assistant that an instruction names", () => {
  const birch = { title: "Birch", status: "running" } as Strand;
  const cedar = { title: "Cedar", status: "running" } as Strand;
  expect(namedIn("birch should read page 2", [birch, cedar])).toBe(birch);
  expect(namedIn("Look at the birches", [birch, cedar])).toBeUndefined();
  expect(namedIn("Birch and Cedar", [birch, cedar])).toBeUndefined();
  expect(namedIn("Birch", [{ ...birch, status: "done" }])).toBeUndefined();
  expect(namedIn("Birchwood is out, says Birch", [birch, cedar]), "not only where it stands first").toBe(birch);
  expect(namedIn("Fleet 10 is late", [{ ...birch, title: "Fleet 1" }])).toBeUndefined();
});
