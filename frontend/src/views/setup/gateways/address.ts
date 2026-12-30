/** "X-Title: Dobby" on each line, or a sentence about the first line that is something else. */
export function readHeaders(text: string): { headers: Record<string, string> } | { problem: string } {
  const headers: Record<string, string> = {};
  for (const line of text.split("\n").map((each) => each.trim()).filter(Boolean)) {
    const [, name, value] = /^([\w-]+)\s*:\s*(.+)$/.exec(line) ?? [];
    if (name === undefined || value === undefined) return { problem: `Write a name, a colon and a value. This line is different: ${line}` };
    headers[name] = value;
  }
  return { headers };
}

export function writeHeaders(headers: Record<string, string>): string {
  return Object.entries(headers)
    .map(([name, value]) => `${name}: ${value}`)
    .join("\n");
}
