// A page that is opened from disk remembers what a person set in its own address, so that it can
// be sent on as it stands. In a frame there is no address to keep anything in.
import type { Values } from './state.ts';

export function fromAddress(hash: string): Values {
  try {
    const kept: unknown = JSON.parse(decodeURIComponent(hash.slice(1)));
    return typeof kept === 'object' && kept !== null && !Array.isArray(kept) ? (kept as Values) : {};
  } catch {
    return {}; // the name of a place in the page
  }
}

export function toAddress(values: Values): void {
  try {
    history.replaceState(null, '', `#${encodeURIComponent(JSON.stringify(values))}`);
  } catch {
    // Some browsers do not allow it for a file. The page then begins anew each time.
  }
}
