// Addresses as people write them: with or without https://, www and a page.

/** Which server an address leads to, or nothing when it is no address. A stored key is only ever sent to the same one. */
export function hostOf(address: string): string {
  try {
    return new URL(/^[a-z]+:\/\//i.test(address) ? address : `https://${address}`).host;
  } catch {
    return "";
  }
}

/** "https://www.example.com/page" is read as "example.com". Returns the first line that is no site. */
export function readSites(text: string): { sites: string[] } | { problem: string } {
  const sites: string[] = [];
  for (const line of text.split(/[\s,]+/).filter(Boolean)) {
    const host = line.replace(/^[a-z]+:\/\//i, "").replace(/^www\./i, "").split(/[/?#]/)[0]!.toLowerCase();
    if (!/^([\p{L}\p{N}-]+\.)+[\p{L}\p{N}-]{2,}$/u.test(host)) return { problem: `This does not look like a site: ${line}` };
    if (!sites.includes(host)) sites.push(host);
  }
  return { sites };
}
