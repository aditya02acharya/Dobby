import { copyPicture, copyText } from "./clipboard";
import { saveFile } from "./download";
import type { Wanted } from "./pointing";

// What leaves the frame of a page: a link, a file, something copied. The page was written by a model.

const LONGEST_ADDRESS = 2_000;
/** No * and no #, which a telephone takes for a command of its own. */
const TELEPHONE = /^tel:(?:[\d+().\- ]|%20)+(?:;ext=\d+)?$/;

/** An address that may be opened, as the browser reads it. Null when it is none, or hides where it leads. */
function known(address: string): URL | null {
  const url = address.length > LONGEST_ADDRESS ? null : URL.parse(address);
  if (!url || url.username !== "" || url.password !== "") return null; // "https://bank.example@elsewhere.example"
  if (url.protocol === "https:" || url.protocol === "mailto:") return url;
  return TELEPHONE.test(url.href) ? url : null;
}

/** The address to open, if it is one of those that stand in the file. Both are read by the same parser. */
export function allowed(address: string, inFile: readonly string[]): URL | null {
  const url = known(address);
  return url && inFile.some((each) => known(each)?.href === url.href) ? url : null;
}

/** Data, never a page or a program. */
const ENDING = /\.(png|svg|csv|json|stl|ics|mid|pdf|txt)$/i;

const LARGEST = 8 * 1024 * 1024;
const LONGEST_COPY = 1_000_000;

/** The name that a file gets: letters of any language, and one ending. Null when it may not be saved. */
export function fileName(name: string): string | null {
  const ending = ENDING.exec(name)?.[0].toLowerCase();
  if (!ending) return null;
  const stem = name.slice(0, -ending.length).replaceAll(/[^\u{200d}\u{200c}\p{L}\p{M}\p{N} _(),+-]+/gu, "-");
  return `${Array.from(stem).slice(0, 80).join("").replaceAll(/^[\s-]+|[\s-]+$/g, "") || "file"}${ending}`;
}

export type Leaves = Exclude<Wanted, { kind: "claim" }>;

/** Null when it is done, else what to say: nothing of the page's own words, which could be about anything. */
export async function leave(wanted: Leaves, linksInFile: () => Promise<readonly string[] | undefined>): Promise<string | null> {
  switch (wanted.kind) {
    case "go": {
      const inFile = await linksInFile();
      if (!inFile) return "Not opened: Dobby could not look the link up in the file. Try it again.";
      const url = allowed(wanted.address, inFile);
      if (!url) return "Not opened: a page can only open https links, telephone numbers and e-mail addresses that stand in its file.";
      if (url.protocol === "https:") window.open(url.href, "_blank", "noopener,noreferrer");
      else Object.assign(document.createElement("a"), { href: url.href }).click();
      return null;
    }
    case "file": {
      const name = fileName(wanted.name);
      if (!name) return "Not saved: a page can save pictures and data, and no pages or programs.";
      if (wanted.bytes.byteLength > LARGEST) return "Not saved: the file is larger than 8 MB.";
      // The type says nothing about the content, so that no browser opens it in place of saving it.
      saveFile(new File([wanted.bytes], name, { type: "application/octet-stream" }));
      return null;
    }
    case "copy": {
      if (typeof wanted.what === "string" && wanted.what.length > LONGEST_COPY) return "Not copied: it is too long.";
      const isCopied = await (typeof wanted.what === "string" ? copyText(wanted.what) : copyPicture(wanted.what));
      return isCopied ? null : "Not copied: the browser did not allow it.";
    }
  }
}
