import type { Ask, Digest, Passage, ReadyAnswer, Spot } from "../../src/api/contract.ts";
import type { JobFixture } from "../build.ts";
import { nothingToDigest } from "../build.ts";
import { chart as chartWork } from "./ended/chart.ts";
import { cups as cupsWork } from "./ended/cups.ts";
import { garden as gardenWork } from "./ended/garden.ts";
import { kitchen as kitchenWork } from "./ended/kitchen.ts";
import { lifts as liftsWork } from "./ended/lifts.ts";
import { tunnel as tunnelWork } from "./ended/tunnel.ts";

// What six ended jobs ask of a person. The jobs themselves are in `ended/`. A model would have
// written these words, and a person wrote them here. Places are looked up as the server does it,
// so words that are no longer in the work stop the fixtures from loading.

export function ended(work: JobFixture, digest: Partial<Digest>): JobFixture {
  const made = { ...nothingToDigest, ...digest };
  // The line under a partial one is the first of its gaps, and stands with them.
  const isPartial = work.detail.outcome?.status === "partial" && work.detail.outcome.gaps.length > 0;
  const headline = isPartial ? work.detail.headline : made.came_of_it || made.look_at[0]?.head || (work.detail.deliverables[0] ?? work.detail).title;
  return {
    ...work,
    detail: {
      ...work.detail,
      headline,
      needs: made.asks.length,
      not_ready: made.still_to_do.filter((each) => !each.unchecked).flatMap((each) => each.names),
      not_checked: made.still_to_do.filter((each) => each.unchecked).flatMap((each) => each.names),
      outcome: work.detail.outcome && { ...work.detail.outcome, digest: made },
    },
  };
}

function located(text: string, quoted: string): [number, number] {
  const start = text.indexOf(quoted);
  if (start < 0) throw new Error(`“${quoted}” is not in the text`);
  return [start, start + quoted.length];
}

export const nowhere = { words: "", path: "", start: null, end: null, cells: "", selector: "", steps: [], text_start: null, text_end: null, part: "" };

/** Words in the only version of a text. */
export function words(work: JobFixture, quoted: string): Spot {
  const file = work.contents.find((each) => each.text?.includes(quoted));
  if (!file?.text) throw new Error(`“${quoted}” is in no file`);
  const [text_start, text_end] = located(file.text, quoted);
  return { ...nowhere, kind: "words", words: quoted, deliverable_id: file.deliverable_id, version: file.version, text_start, text_end };
}

export const answer = (label: string, follows: string, act: ReadyAnswer["act"], more: Partial<ReadyAnswer> = {}): ReadyAnswer => ({
  label,
  follows,
  act,
  does: "",
  says: "",
  shows: [],
  reason: "",
  ...more,
});

export const becomes = (spot: number, text: string) => ({ spot, becomes: text, adds: "" });
const adds = (spot: number, text: string) => ({ spot, becomes: null, adds: text });

export function ask(id: string, text: string, covers: string[], more: Partial<Ask>): Ask {
  return { id, text, look_for: "", run: "", answers: [], only_they_have_it: false, spots: [], passages: [], clause_ids: [], covers, may_answer: [], given: null, ...more };
}

export const nothingToCompare: Passage = { title: "", about: "", text: "", lit: [], source_id: null, action_id: null, url: "" };

/** Part of a source, with the words that decide. */
function from(work: JobFixture, number: number, about: string, text: string, ...lit: string[]): Passage {
  const source = work.detail.sources[number - 1]!;
  located(work.sourceTexts?.[source.id] ?? "", text);
  return { ...nothingToCompare, title: source.title, about, text, lit: lit.map((each) => located(text, each)), source_id: source.id, url: source.url ?? "" };
}

export const cups = ended(cupsWork, {
  asks: [
    ask("ask_cups", "Is a share of lost cups from festivals good enough?", ["check:ck_cups3", "check:ck_cups6", "check:ck_cups8", "check:ck_cups9"], {
      look_for: "The memo says 8 to 14 percent for cafés, but the source speaks of festivals. With no cup lost at all, your own system still costs DKK 6.1 million, and the town's 1.6.",
      answers: [
        answer("Yes, and say so", "The memo says where the range is from.", "change", {
          reason: "the advice is the same at 0 and at 14 percent.",
          does: "Say that the range is from three festivals, that the advice does not hang on it, and that Lindum's cost for a cup may include lost cups already.",
          says: "At three festivals between 8 and 14 percent of the cups were not returned",
          shows: [
            becomes(0, "At three festivals between 8 and 14 percent of the cups were not returned"),
            adds(1, "The advice does not hang on it: without any lost cups our own system would still cost DKK 6.1 million."),
          ],
        }),
        answer("No, find one for cafés", "Dobby tries the report again that should have it.", "change", { does: "Try annex 4 of the Lindum report again, and use its figure for cafés." }),
        answer("I have the figure", "Type it or hand over a file.", "hand_over", { does: "Use the figure that was handed over." }),
      ],
      spots: [
        words(cupsWork, "Between 8 and 14 percent of the cups handed out by cafés are not returned"),
        words(cupsWork, "We have used 11 percent, the middle of that range, in the figures below."),
      ],
      passages: [
        from(
          cupsWork,
          4,
          "Fjord Events, November 2023",
          "At the three festivals between 8 and 14 percent of the cups were not returned.",
          "At the three festivals between 8 and 14 percent of the cups were not returned.",
        ),
        from(
          cupsWork,
          1,
          "Lindum Municipality, March 2025",
          "The return rate depended strongly on where the machines stood. It is reported for each point of sale in the technical annex (annex 4).",
          "It is reported for each point of sale in the technical annex (annex 4).",
        ),
        { ...nothingToCompare, title: "Annex 4: return rates", about: "This page did not open.", url: "https://www.lindum.example/files/annex-4-return-rates.pdf" },
      ],
      clause_ids: ["cl_3", "cl_6"],
    }),
  ],
  look_at: [
    {
      head: "By 1 February: sign up with the town",
      short: "Later, the cafés miss the first day.",
      note: "",
      act_by: "2027-02-01",
      spot: words(cupsWork, "Cafés that want to take part from the first day sign up by 1 February 2027"),
      covers: [],
    },
    {
      head: "5,200 drinks a day is a guess",
      short: "From four cafés, times fourteen. With half as many the town's system costs DKK 800,000 less.",
      note: "",
      act_by: null,
      spot: words(cupsWork, "For 5,200 drinks a day that is 15,600 cups"),
      covers: [],
    },
  ],
  minor: [
    {
      text: "A report by Circular Cups did not open, and one search in Danish failed. Both were for this share.",
      findings: cupsWork.detail.outcome!.disclosures.slice(1),
      covers: ["told:searches", "told:pages"],
    },
  ],
  came_of_it: "Joining the town's system stays the cheaper way.",
});

const OPENS = "The tunnel is planned to open in the autumn of 2031";
const REPORTED = "The company now says that the tunnel will open to traffic in the first half of 2032";

export const tunnel = ended(tunnelWork, {
  asks: [
    ask("ask_tunnel", "Which opening date goes to the council?", ["check:ck_tunnel5", "check:ck_tunnel7", "conflict:cf_tunnel2", "conflict:cf_tunnel4"], {
      look_for: "The company wrote autumn 2031 in March. The later date is newer, but only a newspaper reports it.",
      answers: [
        answer("Both, with their dates", "The council reads who gave which date.", "change", {
          reason: "the members have read the paper, you wrote.",
          does: "Give both opening dates, and say who gave them and when.",
          says: "in the autumn of 2031 or, as reported since, in the first half of 2032",
          shows: [
            becomes(0, "The company's annual report of March 2026 plans the opening for the autumn of 2031. In October the paper reported the first half of 2032, after water was found in the northern section"),
            becomes(1, "to open in the autumn of 2031 or, as reported since, in the first half of 2032"),
          ],
        }),
        answer("Only autumn 2031", "The note stays as it is.", "settle"),
        answer("Only early 2032", "It then rests on the newspaper alone.", "change", {
          does: "Give the first half of 2032 as the opening, as the paper reports it.",
          shows: [becomes(0, "The tunnel is now expected to open in the first half of 2032"), becomes(1, "to open in the first half of 2032")],
        }),
      ],
      spots: [words(tunnelWork, OPENS), words(tunnelWork, "to open in the autumn of 2031")],
      passages: [
        from(tunnelWork, 3, "The company, March 2026", `${OPENS}.`, `${OPENS}.`),
        from(tunnelWork, 4, "Skarsund Dagblad, October 2026", `${REPORTED}, after water was found in the northern section in August.`, REPORTED),
      ],
      clause_ids: ["cl_5"],
    }),
  ],
  still_to_do: [
    {
      id: "todo_tunnel",
      names: ["the year of the first toll forecast"],
      does: "Say that the 20 years are from the decision document of May 2023.",
      note: "The passage gives no year. 2023 is the date of the document.",
      unchecked: false,
      may_leave: true,
      spots: [words(tunnelWork, "In 2023 the ministry expected 20 years")],
      clause_ids: [],
      covers: ["check:ck_tunnel6"],
    },
  ],
  minor: [
    {
      text: "The three costs do not contradict each other. NOK 4.1 billion is the plan of 2023 at old prices, 5.6 today's estimate with the risk allowance, 4.9 the contracts signed so far.",
      findings: [tunnelWork.detail.conflicts[0]!.summary, tunnelWork.detail.conflicts[2]!.summary],
      covers: ["conflict:cf_tunnel1", "conflict:cf_tunnel3"],
    },
  ],
  came_of_it: "The cost of NOK 5.6 billion stands.",
});

const DRIPS = "Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat";
const EXCEPTIONS = "In besonderen Fällen kann der Vorstand Ausnahmen zulassen.";

export const garden = ended(gardenWork, {
  asks: [
    ask("ask_garden1", "Gehört auch das Recht des Vorstands auf den Aushang?", ["check:ck_garden2"], {
      look_for: "Der Vorstand kann in besonderen Fällen Ausnahmen zulassen. Beschlossen ist noch keine. Du wolltest alle Ausnahmen auf dem Blatt.",
      answers: [
        answer("Nein, weglassen", "Das Merkblatt bleibt, wie es ist.", "settle", { reason: "wenn es am Tor steht, fragt jeder danach." }),
        answer("Ja, aufnehmen", "Es kommt ein Satz dazu.", "change", {
          does: "Einen Satz über das Recht des Vorstands aufnehmen.",
          says: EXCEPTIONS,
          shows: [adds(0, EXCEPTIONS)],
        }),
      ],
      spots: [words(gardenWork, "Was du neu gesetzt hast, darfst du zwei Wochen lang auch tagsüber gießen")],
      passages: [from(gardenWork, 1, "Nr. 4", `Neu gesetzte Pflanzen dürfen in den ersten zwei Wochen auch tagsüber gegossen werden. ${EXCEPTIONS}`, EXCEPTIONS)],
      clause_ids: ["cl_2"],
    }),
    ask("ask_garden2", "Sollen drei schwere Wörter für Kinder erklärt werden?", ["check:ck_garden3"], {
      look_for: "Es sind Tröpfchenbewässerung, Zeitschaltuhr und Zisterne. Alles andere ist einfach geschrieben.",
      answers: [
        answer("Nein, so lassen", "Das Merkblatt bleibt, wie es ist.", "settle", { reason: "die Wörter stehen so im Beschluss." }),
        answer("Ja, kurz erklären", "Jedes der drei Wörter bekommt ein paar einfache Worte dazu.", "change", {
          does: "Tröpfchenbewässerung, Zeitschaltuhr und Zisterne kurz erklären.",
          shows: [adds(0, "(das ist ein Schlauch mit kleinen Löchern, den eine Uhr an- und ausstellt)"), adds(1, "(das ist der große Tank für Regenwasser)")],
        }),
      ],
      spots: [words(gardenWork, DRIPS), words(gardenWork, "Mit Wasser aus der Zisterne darfst du immer gießen")],
      passages: [
        from(gardenWork, 1, "Nr. 2", "Wer aus der Zisterne schöpft, darf jederzeit gießen.", "Zisterne"),
        from(gardenWork, 1, "Nr. 3", `${DRIPS}.`, "Tröpfchenbewässerung", "Zeitschaltuhr"),
      ],
      clause_ids: ["cl_3"],
    }),
  ],
});

const total: Spot = { ...nowhere, kind: "cells", cells: "Yearly cost!B7", words: "231500", deliverable_id: "del_costs", version: 1 };
const COOKED = "In primary schools that cook on site, 81 percent of the pupils ate a school lunch in 2025.";
const COUNTED = "Average over the spring term: 68 percent of the pupils ate a school lunch.";

export const kitchen = ended(kitchenWork, {
  asks: [
    ask("ask_kitchen1", "May the school put an extraction hood through the roof?", ["question:qu_1", "action:act_kitchen", "told:refused"], {
      look_for: "Without a hood the kitchen cannot be used. The lease in your files does not say who decides about the roof.",
      answers: [
        answer("I do not know, ask them", "The e-mail is written. You read it before it goes.", "propose", {
          reason: "nothing in your files settles it.",
          does: "Show the e-mail to the landlord, and send it once it is approved.",
        }),
        answer("Yes, the school may", "The proposal stands and says so.", "change", {
          does: "Say in the proposal that the school may fit the hood.",
          shows: [adds(1, "The school may fit the hood itself.")],
        }),
        answer("The landlord decides", "The proposal then depends on the landlord.", "change", {
          does: "Make the proposal depend on the landlord's yes.",
          shows: [adds(1, "The landlord has to agree to the hood first.")],
        }),
      ],
      spots: [words(kitchenWork, "Extraction hood"), words(kitchenWork, "The governors decide on 21 January.")],
      passages: [
        {
          ...nothingToCompare,
          title: "Ask the landlord about the extraction hood",
          about: "E-mail to j.okafor@holmbridge-estates.example. Not sent, because the limits of this job did not allow it.",
          text: "Dear Ms Okafor, may we put an extraction hood through the roof?",
          action_id: "act_kitchen",
        },
      ],
    }),
    ask("ask_kitchen2", "How many of the 420 pupils will eat?", ["question:qu_2", "conflict:cf_kitchen1"], {
      look_for: "Your own count last spring was 68 percent, with meals delivered. In the county's schools that cook themselves it is 81.",
      answers: [
        answer("Show both", "The proposal gives £3.72 a meal at 81 percent and £3.98 at 68.", "change", {
          reason: "cooking stays the cheaper way in both.",
          does: "Give the cost of a meal at 81 and at 68 percent.",
          shows: [becomes(0, "If 81 percent of the pupils eat at school, a meal costs £3.72, and £3.98 at the 68 percent of last spring. At 81 percent")],
        }),
        answer("81 percent", "The proposal stays with it.", "settle"),
        answer("68 percent", "A meal costs £3.98 instead of £3.72.", "change", {
          does: "Reckon with 68 percent.",
          shows: [becomes(0, "If 68 percent of the pupils eat at school")],
        }),
      ],
      spots: [words(kitchenWork, "If 81 percent of the pupils eat at school")],
      passages: [
        from(kitchenWork, 1, "Your file", COUNTED, "Average over the spring term: 68 percent"),
        from(kitchenWork, 4, "Calder County Council, December 2025", `${COOKED} In schools with delivered hot meals it was 64 percent.`, "81 percent of the pupils ate a school lunch"),
      ],
    }),
    ask("ask_kitchen3", "Can the governors decide without a price for a cold meal?", ["check:ck_kitchen1", "told:pages"], {
      look_for: "No price could be found. A cold meal might be cheaper than cooking, and nobody has looked at one.",
      answers: [
        answer("Yes, leave it open", "The proposal stays as it is.", "settle"),
        answer("No, ask for a price", "Dobby writes to the supplier. You read it before it goes.", "change", {
          does: "Write an e-mail to the supplier of cold meals that asks for a price, and put it up for approval.",
        }),
        answer("I have a price", "Type it or hand over the offer.", "hand_over", { does: "Add the cold meal with the price that was handed over." }),
      ],
      spots: [words(kitchenWork, "We did not find a price for a delivered cold meal")],
      passages: [{ ...nothingToCompare, title: "Prices for schools", about: "This page did not open.", url: "https://lunchbox-direct.example/schools/prices" }],
      clause_ids: ["cl_1"],
    }),
  ],
  still_to_do: [
    {
      id: "todo_kitchen1",
      names: ["the cost of a meal"],
      does: "Correct the total in the workbook, and the cost of a meal and the saving that rest on it.",
      // The right cost hangs on how many eat, which is still open.
      note: "The yearly total in the workbook was typed by hand and leaves out part of its figures. So a meal costs more than £3.58, and less is saved.",
      unchecked: false,
      may_leave: true,
      spots: [words(kitchenWork, "A meal then costs £3.58 instead of £5.10, which saves about £98,000 a year."), total],
      clause_ids: [],
      covers: ["check:ck_kitchen10", "check:ck_kitchen11"],
    },
    {
      id: "todo_kitchen2",
      names: ["the grant"],
      does: "Correct the grant to what the guidance for 2027 says.",
      note: "40 percent, at most £25,000, and nothing for the hood. The 60 percent was for 2026.",
      unchecked: false,
      may_leave: true,
      spots: [words(kitchenWork, "The school food grant pays 60 percent of the cost of the equipment"), words(kitchenWork, "and a grant pays 60 percent of it")],
      clause_ids: [],
      covers: ["check:ck_kitchen8"],
    },
    {
      id: "todo_kitchen3",
      names: ["the price of a delivered meal"],
      does: "Set the £5.10 beside the £4.20 to £4.60 that schools in the county pay.",
      note: "Schools in the county pay £4.20 to £4.60. The £5.10 is the list price of one supplier.",
      unchecked: false,
      may_leave: true,
      spots: [words(kitchenWork, "A hot meal costs £5.10 delivered")],
      clause_ids: [],
      covers: ["check:ck_kitchen9", "conflict:cf_kitchen2"],
    },
    {
      id: "todo_kitchen4",
      names: ["the hours of the staff"],
      does: "Say how the 24 hours are shared between the three posts.",
      note: "It is 24 hours for all three together. Nothing says how they are shared.",
      unchecked: false,
      may_leave: true,
      spots: [words(kitchenWork, "We need one cook and two kitchen assistants, who work 24 hours a day together")],
      clause_ids: ["cl_5"],
      covers: ["check:ck_kitchen5"],
    },
  ],
  minor: [
    { text: "“Old quote 2019.txt” was taken as background only.", findings: [kitchenWork.detail.outcome!.disclosures[3]!], covers: ["told:background"] },
    { text: "The final cost of one call is not known yet. It is at most $0.31.", findings: [kitchenWork.detail.outcome!.disclosures[4]!], covers: ["told:cost"] },
    {
      text: "Two searches failed. They were for the price of a cold meal and for the hours of the staff.",
      findings: [kitchenWork.detail.outcome!.disclosures[5]!],
      covers: ["told:searches"],
    },
  ],
  came_of_it: "Cooking at school is still cheaper.",
});

export const lifts = ended(liftsWork, {
  look_at: [
    {
      head: "By 26 January: object to the new price",
      short: "Or £5,769.72 more a year counts as agreed. The board meets only on 3 February.",
      note: "By 26 January 2027: object in writing, or £5,769.72 more a year counts as agreed. The board meets on 3 February, after that day.",
      act_by: "2027-01-26",
      spot: words(liftsWork, "The new price applies from 1 April 2027 unless the cooperative objects in the way described above."),
      covers: [],
    },
    {
      head: "By 31 January: give notice, or stay until 2033",
      short: "The board meets after that day too.",
      note: "By 31 January 2027: give notice, or the contract runs until 31 July 2033. The board meets after that day too.",
      act_by: "2027-01-31",
      spot: words(liftsWork, "Notice has to reach the contractor by 31 January 2027 at the latest."),
      covers: [],
    },
    {
      head: "Lift 8: its door drive is not covered",
      short: "Replacing it costs £14,200. The offer ends on 28 February.",
      note: "Its door drive is not covered. It caused 52 of the 61 days the lift stood still this year. Replacing it costs £14,200, and the offer ends on 28 February 2027.",
      act_by: "2027-02-28",
      spot: words(liftsWork, "as the following table shows"),
      covers: [],
    },
  ],
});

const drawn: Spot = { ...nowhere, kind: "file", part: "under the lines", deliverable_id: "del_gap", version: 1 };

export const chart = ended(chartWork, {
  asks: [
    ask("ask_chart", "Does the strongest model belong in the comparison?", ["check:ck_chart1"], {
      look_for: "Model K scores 173.2 and the best closed model 170.4. It was left out, because no source says whether its weights are open.",
      answers: [
        answer("Leave it out, and say so", "The gap stays at 15.3. A line under the graph says why.", "change", {
          reason: "no source says where it belongs.",
          does: "Name Model K under the graph, and say why it is not in it.",
          says: "Not shown: Model K (173.2). Its source does not say whether its weights are open.",
          shows: [adds(0, "Not shown: Model K (173.2). Its source does not say whether its weights are open.")],
        }),
        answer("Show it as its own point", "The gap stays at 15.3. Model K stands above both lines.", "change", { does: "Draw Model K as a point of its own." }),
        answer("Count it as closed", "The gap becomes 18.1.", "change", {
          does: "Count Model K as closed. The gap becomes 18.1 points.",
          shows: [adds(0, "Model K (173.2) is counted as closed. The gap is 18.1 points.")],
        }),
      ],
      spots: [drawn],
      passages: [
        from(chartWork, 1, "The index, December 2026", "Model K, 173.2, category: Other, access: limited", "Model K, 173.2, category: Other"),
        from(chartWork, 2, "The index", "Other: models whose weights are not described by the developer.", "weights are not described by the developer"),
      ],
      clause_ids: ["cl_1"],
    }),
  ],
  look_at: [
    {
      head: "The index itself speaks of 8 points",
      short: "That is the average over two years. The 15.3 is the gap today.",
      note: "The index names a gap of 8 points. That is the average over the two years, and the graph shows the gap today.",
      act_by: null,
      spot: null,
      covers: [],
    },
  ],
  minor: [
    {
      text: "Two data files did not open. The figures come from the table on the page.",
      findings: [chartWork.detail.outcome!.disclosures[1]!],
      covers: ["told:pages"],
    },
    { text: "One cited page has no date.", findings: [chartWork.detail.outcome!.disclosures[0]!], covers: ["told:undated"] },
    {
      text: "Nobody else has judged the picture. Two tries failed.",
      findings: [chartWork.detail.checks[3]!.summary],
      covers: ["check:ck_chart4", "check:ck_chart5"],
    },
  ],
  came_of_it: "On 30 December 2026 the gap is 15.3 points.",
});

/** Under the scenario `ended`. */
export const endedJobs: readonly JobFixture[] = [chart, cups, tunnel, garden, kitchen, lifts];
