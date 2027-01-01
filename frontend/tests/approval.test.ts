import { describe, expect, it } from "vitest";
import type { Action, ActionStatus, Check, CheckStatus } from "@/api/contract";
import { compareActions } from "@/views/approval/compare";
import { attachedFiles, readAttached, readContent, readValues } from "@/views/approval/content";
import { effectOf, readRemarks } from "@/views/approval/effect";
import { mayDecide, stageOf } from "@/views/approval/stage";
import { unseenWords } from "@/views/approval/unseen";
import { ruleWords } from "@/views/approval/Why";
import { letterAction, requestAction, toolAction } from "../fixtures/actions.ts";
import { check as madeCheck } from "../fixtures/build.ts";
import { STORY_NOW } from "../fixtures/clock.ts";
import { depot } from "../fixtures/jobs/depot.ts";
import { people } from "../fixtures/setup.ts";

const letter = { from: "Dobby <d@own.example>", to: ["a@one.example"], subject: "Two questions", body: "To: is a word here.\n\nReply by 12 January." };
const file = { deliverable_id: "del_1", title: "Load (final)", version: 2, format: "pdf", name: "Load (final).pdf", bytes: 84_210 };

describe("readContent", () => {
  it("takes an email apart, and leaves its text alone", () => {
    const content = readContent(letterAction("x", { ...letter, bcc: ["b@two.example"], attached: [file, { ...file, name: "Other.pdf" }] }));
    expect(content.kind).toBe("email");
    expect(content.fields.map(({ key }) => key)).toEqual(["from", "to", "bcc", "subject", "attached"]);
    expect(content.body).toBe(letter.body);
    expect(readAttached(content.fields.at(-1)!.value.split("\n")[0]!)).toEqual({ name: "Load (final).pdf", version: 2, size: 84_210 });
  });

  it("separates a request from what Dobby does afterwards", () => {
    const check = { url: "https://a.example/", text: "Received" };
    const content = readContent(requestAction("x", { method: "PUT", url: "https://a.example/b", body: "One\n\nTwo", check }));
    expect(content.body).toBe("One\n\nTwo");
    expect(content.afterwards).toBe("Afterwards Dobby looks for “Received” at https://a.example/.");
  });

  it("does not take a sentence in the content for a check that nobody asked for", () => {
    const body = "Text\n\nAfterwards Dobby looks for “x” at https://a.example/.";
    const content = readContent(requestAction("x", { method: "POST", url: "https://a.example/b", body }));
    expect(content).toMatchObject({ body, afterwards: "" });
  });

  it("reads the values of a tool", () => {
    const content = readContent(toolAction("x", { name: "book", system: "Fleet register", values: { bus: 7, days: ["a", "b"], keep: true } }));
    expect(content.fields.map(({ value }) => value)).toEqual(["book", "Fleet register"]);
    expect(readValues(content.body)).toEqual([
      { name: "bus", value: "7" },
      { name: "days", value: "a, b" },
      { name: "keep", value: "yes" },
    ]);
    expect(readValues('{"deep": {"a": 1}}')).toBeNull();
    expect(readValues("not JSON")).toBeNull();
  });

  it("shows a preview it cannot read in full", () => {
    expect(readContent({ tool: "email", preview: "Something else" })).toEqual({ kind: "text", fields: [], body: "Something else", afterwards: "" });
  });
});

const about = (deliverable_id: string | null, status: CheckStatus, more: Partial<Check> = {}) => madeCheck("one", null, "Headings", status, { deliverable_id, ...more });

describe("unseenWords", () => {
  const action = letterAction("x", { ...letter, attached: [file, { ...file, deliverable_id: "del_2" }] });
  const files = [
    { ...depot.detail.deliverables[0]!, id: "del_1", title: "Load", current_version: 2 },
    { ...depot.detail.deliverables[0]!, id: "del_2", title: "Fleet", current_version: 2 },
  ];
  const words = (checks: Check[], deliverables = files) => unseenWords({ checks, deliverables }, action);

  it("says it as long as nothing was checked", () => expect(words([about("del_1", "stale")])).toBe("After your yes it is sent as it stands, before any check."));

  it("names the attached files whose checks are not done, whatever else was checked", () => {
    const first = [about(null, "passed"), about("del_1", "passed"), about("del_1", "stale")];
    expect(words([...first, about("del_2", "passed")])).toBe("After your yes it is sent as it stands, before “Load” is checked.");
    expect(words([...first, about("del_2", "running")])).toBe("After your yes it is sent as it stands, before “Load” and “Fleet” are checked.");
  });

  it("names a file that no check is about", () => expect(words([about(null, "passed"), about("del_1", "passed")])).toBe("After your yes it is sent as it stands, before “Fleet” is checked."));

  it("says which failed, unless somebody accepted that", () => {
    expect(words([about("del_1", "failed"), about("del_1", "stale"), about("del_2", "passed")])).toBe("After your yes it is sent as it stands, before “Load” is checked. “Load” failed a check.");
    expect(words([about("del_1", "failed", { accepted_in: 1 }), about("del_2", "waived")])).toBe("");
  });

  it("says that there is a newer version, and not that the older one will be checked", () => {
    const newer = files.map((each) => ({ ...each, current_version: 3 }));
    expect(words([about("del_1", "stale")], [newer[0]!])).toBe("Version 2 of “Load” is not the newest.");
    expect(words([about("del_1", "passed")], newer)).toBe("Version 2 of “Load” and version 2 of “Fleet” are not the newest.");
  });

  it("is silent once all were checked, and about attachments that the record does not tell", () => {
    expect(words([about("del_1", "passed"), about("del_2", "could_not_run")])).toBe("");
    for (const payload of [{}, { attachments: null }, { attachments: [null, "Load", {}, { deliverable_id: "del_1" }] }]) {
      expect(unseenWords({ checks: [about("del_1", "passed"), about("del_1", "stale")], deliverables: files }, { ...action, payload })).toBe("");
      expect(unseenWords({ checks: [], deliverables: files }, { ...action, payload })).toContain("before any check.");
    }
  });
});

describe("compareActions", () => {
  const first = letterAction("one", { ...letter, terms: "Reply by 12 January" });

  it("numbers changes in reading order, each once", () => {
    const next = letterAction("two", {
      ...letter,
      to: ["a@one.example", "c@three.example"],
      body: letter.body.replace("12", "15"),
      attached: [file],
      terms: "Reply by 15 January",
      replaces: first,
    });
    const { changes, byField, body } = compareActions(next, first);
    expect(changes.map(({ number, where }) => [number, where])).toEqual([
      [1, "To"],
      [2, "Attached"],
      [3, "In the text"],
      [4, "Terms"],
    ]);
    expect(changes[0]!.stretches.filter((each) => each.changed)).toEqual([{ before: "", after: "c@three.example", changed: true }]);
    expect(changes[2]!.stretches.map(({ after }) => after).join("")).toBe("Reply by 15 January.");
    expect(byField.get("terms")!.number).toBe(4);
    // Nobody is sent to the text for a change that stands among the terms.
    expect(changes.map(({ beside }) => beside ?? false)).toEqual([false, false, false, true]);
    expect(body.flatMap(({ number }) => number ?? [])).toEqual([3]);
  });

  it("says when a file changed behind the same name", () => {
    const before = letterAction("one", { ...letter, attached: [file] });
    const after = letterAction("two", { ...letter, attached: [file], replaces: before });
    const { changes } = compareActions(after, before);
    expect(changes).toHaveLength(1);
    expect(changes[0]!.note).toContain("has changed");
  });

  it("shows a field that is gone", () => {
    const before = letterAction("one", { ...letter, cc: ["b@two.example"] });
    const { dropped, byField } = compareActions(letterAction("two", { ...letter, replaces: before }), before);
    expect(dropped.map(({ key }) => key)).toEqual(["cc"]);
    expect(byField.get("cc")!.number).toBe(1);
  });

  it("finds nothing in an action that replaces none", () => {
    expect(compareActions(first, undefined).changes).toEqual([]);
  });
});

describe("attachedFiles", () => {
  it("leads to the very version and format that would be sent, and to nothing it cannot be sure of", () => {
    const files = attachedFiles("job_1", { payload: { attachments: [file, { deliverable_id: "del_2", version: 1 }, { title: "Lost" }] } });
    expect(files[0]).toBe("/api/jobs/job_1/deliverables/del_1/versions/2/download?format=pdf");
    expect(files[1]).toContain("/del_2/versions/1/download");
    expect(files[2]).toBeNull();
    expect(attachedFiles("job_1", { payload: {} })).toEqual([]);
  });
});

describe("the words of an action", () => {
  it("name the effect and how often", () => {
    expect(effectOf({ tool: "email", verb: "share" }).approve).toBe("Send this email once");
    expect(effectOf({ tool: "web_request", verb: "change" })).toMatchObject({ approve: "Make this change once", noun: "this request" });
    expect(effectOf({ tool: "mcp", verb: "spend" }).approve).toBe("Commit this money once");
  });

  it("keep a look-alike apart from what is merely outside", () => {
    expect(readRemarks("examp1e.com resembles your own example.com but is not it; outside your organisation: examp1e.com")).toEqual({
      outside: "Outside your organisation: examp1e.com",
      warnings: ["examp1e.com resembles your own example.com but is not it"],
    });
    expect(readRemarks("")).toEqual({ outside: "", warnings: [] });
  });
});

const stage = (status: ActionStatus, more: Partial<Action> = {}) => {
  const action = { ...letterAction("x", letter), status, decided_by: "Mara Lindqvist", decided_at: "2026-12-30T10:21:00Z", ...more };
  return stageOf(action, { effect: effectOf(action), me: "Mara Lindqvist", now: Date.parse(STORY_NOW), successor: undefined, job: { status: "waiting" } });
};

describe("stageOf", () => {
  it("asks only where a person can still answer", () => {
    const asking = (["proposed", "approved", "executing", "confirmed", "failed", "unknown", "denied", "voided", "expired"] as const)
      .map((status) => [status, stage(status).asks])
      .filter(([, asks]) => asks !== "nothing");
    expect(asking).toEqual([
      ["proposed", "decision"],
      ["unknown", "settling"],
    ]);
  });

  it("puts crop marks only round what may leave or has left", () => {
    expect(["failed", "denied", "voided", "expired"].map((status) => stage(status as ActionStatus).crop)).toEqual([null, null, null, null]);
    expect(stage("proposed").crop?.marks).toBe("proposed");
    expect(stage("confirmed").crop?.marks).toBe("approved");
  });

  it("does not show an approval that nobody gave", () => {
    const allowed = stage("confirmed", { decided_by: "your limits" });
    expect(allowed.crop?.marks).toBe("proposed");
    expect(allowed.outcome!.more.join(" ")).toContain("Your limits allowed this without asking.");
    expect(stage("denied", { decided_by: "your limits", guidance: "Not there." })).toMatchObject({ rule: "Not there." });
  });

  it("says who decided and when", () => {
    expect(stage("approved").outcome!.said).toBe("You approved this at 10:21.");
    expect(stage("denied", { decided_by: "Tom Braddock", decided_at: "2026-12-29T16:12:00Z" }).outcome!.said).toBe(
      "Tom Braddock refused this yesterday at 16:12. Nothing has been sent.",
    );
  });
});

describe("mayDecide", () => {
  const [owner, approver, viewer] = [people[0]!, people.find((each) => each.role === "approver")!, people.find((each) => each.role === "viewer")!];
  const job = { requested_by: owner.name, approvers: [] as string[] };

  it("lets owners decide, and approvers who were named or who asked", () => {
    expect(mayDecide(owner, job)).toBe(true);
    expect(mayDecide(approver, job)).toBe(false);
    expect(mayDecide(approver, { ...job, approvers: [approver.name] })).toBe(true);
    expect(mayDecide(viewer, { ...job, approvers: [viewer.name] })).toBe(false);
  });
});

describe("ruleWords", () => {
  const { limits } = depot.detail;
  const allowed = { ...depot.detail, limits: { ...limits, sources: [], permissions: { ...limits.permissions, share: "allow" as const } } };
  const words = (exposure: string[]) => ruleWords({ ...letterAction("x", letter), exposure }, allowed);
  // As the server writes them.
  const again = "Exactly this was already done on 30 December, 10:21. This would do it once more.";
  const toSome = "This job has already sent exactly this to a@one.example on 30 December, 10:21.";
  const near = "This job has already sent something to a@one.example on 30 December, 10:21: Email “Two questions” to a@one.example.";
  const unsettled = "This may repeat an earlier action to the same place: nobody knows whether \"Email\" happened. Settle that one first.";
  const read = "With this action it could send private material out on somebody else's instruction, so a person always decides.";
  const guess = "Dobby assumed: The offer is still open. Nobody has confirmed it.";

  it.each([
    ["what it has read", [near, read], "What it has read means that it has to ask all the same."],
    ["the repeat, whatever it has read", [again, guess, read], "This repeats something it has already done, so it has to ask all the same."],
    ["a repeat for some of them", [toSome, read], "This repeats something it has already done, so it has to ask all the same."],
    ["what may have happened", [unsettled], "This may repeat something it has already done, so it has to ask all the same."],
    ["a guess", [guess, near], "This may rest on something that nobody has confirmed, so it has to ask all the same."],
    ["no name of a file", [guess, "This job has read text written by others, which could try to mislead it: notes, so a person always decides."], "This may rest on something that nobody has confirmed, so it has to ask all the same."],
    ["nothing that nobody recorded", ["Ann approved this earlier and may no longer do so."], "This one has to ask all the same."],
  ])("gives as the reason %s", (_, exposure, reason) => {
    expect(words(exposure)).toBe(`The limits say that it may share without asking. ${reason}`);
  });
});
