import type { FileInfo } from "@/api/contract";
import { count } from "@/lib/time";

/** What somebody has to know about a file without opening it. The strong part comes first. */
export interface Trouble {
  strong: string;
  rest?: string;
}

const PROVIDER = "provider key";

/** What was not read, and what is hidden. Nothing for a file that was read whole. */
export function troublesOf({ name, readable, note, receipt, origin }: Pick<FileInfo, "name" | "readable" | "note" | "receipt" | "origin">): Trouble[] {
  const troubles: Trouble[] = receipt.missing.map(({ text }) => ({ strong: text }));
  if (troubles.length === 0 && !readable) troubles.push({ strong: note || "Dobby could not read it." });
  if (origin.partial) troubles.push({ strong: "That result was not complete." });
  const key = receipt.secrets.find(({ kind }) => kind === PROVIDER);
  if (key) troubles.push({ strong: `Line ${key.line} looks like a key for a model provider.`, rest: "Add it in Setup, Gateways, and remove it here." });
  const secrets = receipt.secrets.filter(({ kind }) => kind !== PROVIDER);
  if (secrets.length > 0) {
    const places = new Set(secrets.map(({ member }) => member || name));
    const where = places.size === 1 ? `${secrets[0]!.member || "It"} has` : `${places.size} files have`;
    const what = count(secrets.length, "value that looks like a secret", "values that look like secrets");
    troubles.push({ strong: `${where} ${what}.`, rest: "Hidden from the models." });
  }
  return troubles;
}
