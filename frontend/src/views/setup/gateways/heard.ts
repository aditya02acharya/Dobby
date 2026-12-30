import type { GatewayPreset, SecretGuess } from "@/api/contract";
import type { Entered, Pasted } from "./paste";

/** What Dobby makes of a paste, in words. It never holds the secret, only its end. */
export interface Heard {
  message: string;
  ending: string;
  warning: string;
  /** The secrets that came with it. They are not asked for again. */
  given: readonly (keyof Entered)[];
}

const SECRETS = ["api_key", "secret_access_key", "session_token", "service_account", "client_secret", "certificate"] as const;

/** `entered` is what the draft took over: a key that cannot be used is not in it. */
export function hear(pasted: Pasted, entered: Entered, guess: SecretGuess | null, preset: GatewayPreset | undefined): Heard {
  // Of the first half of a lasting AWS key, the server says that the second is missing. Here it may have come along.
  const isWhole = entered.access_key_id.startsWith("AKIA") && entered.secret_access_key !== "";
  const given = SECRETS.filter((field) => entered[field] !== "");
  return { given, message: messageOf(pasted, guess, preset), ending: endingOf(entered), warning: isWhole ? "" : (guess?.warning ?? "") };
}

function messageOf({ address, clue, named }: Pasted, guess: SecretGuess | null, preset: GatewayPreset | undefined): string {
  const known = guess !== null && guess.kind !== "unknown";
  if (address !== "") {
    const beside = clue === "" ? "" : `, with ${known ? guess.kind : "a key"}`;
    if (preset && preset.key !== "custom") return `This looks like an address of ${preset.name}${beside}.`;
    return `This looks like the address of a gateway that Dobby does not know${beside}. It has to speak the OpenAI API.`;
  }
  if (known) return guess.message;
  if (named && preset) return `It was called ${named.by}, so this looks like a key for ${preset.name}.`;
  return guess?.message ?? "Choose the service it belongs to.";
}

/** Enough to compare with the key at the provider, and as much as is shown once it is stored. */
function endingOf(entered: Entered): string {
  if (entered.secret_access_key) return "Its secret came with it.";
  const [what, secret] = entered.api_key ? ["The key", entered.api_key] : entered.client_secret ? ["The secret", entered.client_secret] : ["", ""];
  return secret.length >= 12 ? `${what} ends in ${secret.slice(-4)}.` : "";
}
