import type { ReadyAnswer } from "@/api/contract";

/** An answer to a question that the page asks by itself: nothing in a file changes with it. */
export const plainAnswer = (label: string, follows = "", act: ReadyAnswer["act"] = "go_on"): ReadyAnswer => ({ label, follows, act, does: "", says: "", shows: [], reason: "" });

/** Whether something arrived is a question of fact, so neither answer is Dobby's choice. */
export const itHappened: readonly ReadyAnswer[] = [
  plainAnswer("It did", "Dobby will not do it again.", "happened"),
  plainAnswer("It did not", "Dobby asks you before it tries again.", "did_not_happen"),
];
