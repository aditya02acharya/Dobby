import type { Action } from "@/api/contract";

/** The words for one kind of effect, so that every part of the page names the same thing. */
export interface Effect {
  /** What the approval covers: "this email". */
  noun: string;
  /** The button that lets it happen, with how often. */
  approve: string;
  decline: string;
  /** "Sent" in "Sent at 10:44", and after "Approved, not yet". */
  done: string;
  doing: string;
  nothing: string;
  /** Settling an effect whose outcome nobody knows. */
  question: string;
  yes: string;
  no: string;
}

const email: Effect = {
  noun: "this email",
  approve: "Send this email once",
  decline: "Do not send it",
  done: "sent",
  doing: "Being sent now.",
  nothing: "Nothing has been sent.",
  question: "Did it arrive?",
  yes: "It arrived",
  no: "It did not arrive",
};

const settle = { question: "Did it happen?", yes: "It happened", no: "It did not happen" };

const byVerb: Record<Action["verb"], Omit<Effect, "noun">> = {
  inspect: { ...settle, approve: "Read this once", decline: "Do not read it", done: "read", doing: "Being read now.", nothing: "Nothing has been read." },
  draft: { ...settle, approve: "Write this once", decline: "Do not write it", done: "written", doing: "Being written now.", nothing: "Nothing has been written." },
  change: { ...settle, approve: "Make this change once", decline: "Do not change it", done: "changed", doing: "Being changed now.", nothing: "Nothing has been changed." },
  share: { ...settle, approve: "Send this once", decline: "Do not send it", done: "sent", doing: "Being sent now.", nothing: "Nothing has been sent." },
  publish: { ...settle, approve: "Publish this once", decline: "Do not publish it", done: "published", doing: "Being published now.", nothing: "Nothing has been published." },
  spend: { ...settle, approve: "Commit this money once", decline: "Do not commit it", done: "committed", doing: "Being committed now.", nothing: "No money has been committed." },
};

export function effectOf(action: Pick<Action, "tool" | "verb">): Effect {
  if (action.tool === "email") return email;
  return { ...byVerb[action.verb], noun: action.tool === "web_request" ? "this request" : "these values" };
}

const isOutside = (remark: string) => /^outside your organisation/i.test(remark);
/** An address keeps its own spelling, which is what a remark about a look-alike is about. */
const sentence = (remark: string) => (/^\S+\.\S/.test(remark) ? remark : remark.charAt(0).toUpperCase() + remark.slice(1));

/** What the server noticed about the destination. Being outside is usual, anything else needs a second look. */
export function readRemarks(note: string): { outside: string; warnings: string[] } {
  const remarks = note.split("; ").filter(Boolean);
  return {
    outside: remarks.filter(isOutside).map(sentence).join(" "),
    warnings: remarks.filter((remark) => !isOutside(remark)).map(sentence),
  };
}
