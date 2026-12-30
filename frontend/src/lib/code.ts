// What a program looks like on the page: its comments step back, and nothing else has a colour.

export interface CodePart {
  text: string;
  comment: boolean;
}

interface Comments {
  line: readonly string[];
  block?: readonly [open: string, close: string];
}

const HASH: Comments = { line: ["#"] };
const SLASHES: Comments = { line: ["//"], block: ["/*", "*/"] };
const MARKUP: Comments = { line: [], block: ["<!--", "-->"] };

const languages: Record<string, Comments> = {
  ...Object.fromEntries(["py", "rb", "sh", "bash", "yml", "yaml", "toml", "pl", "r", "dockerfile", "makefile", "ps1"].map((ending) => [ending, HASH])),
  ...Object.fromEntries(
    ["js", "mjs", "cjs", "jsx", "ts", "tsx", "java", "c", "h", "cc", "cpp", "hpp", "cs", "go", "rs", "swift", "kt", "scala", "php", "dart"].map((ending) => [ending, SLASHES]),
  ),
  css: { line: [], block: ["/*", "*/"] },
  scss: SLASHES,
  sql: { line: ["--"], block: ["/*", "*/"] },
  lua: { line: ["--"] },
  html: MARKUP,
  xml: MARKUP,
  svg: MARKUP,
  m: { line: ["%"] },
  tex: { line: ["%"] },
  ini: { line: [";", "#"] },
};

const endingOf = (path: string): string => path.toLowerCase().split("/").at(-1)!.split(".").at(-1)!;

/** The lines of a file, each cut into what is comment and what is not. */
export function codeLines(text: string, path: string): CodePart[][] {
  const lines = text.replace(/\n$/, "").split("\n").map((line) => line.replace(/\r$/, ""));
  const comments = languages[endingOf(path)];
  if (!comments) return lines.map((line) => [{ text: line, comment: false }]);
  let inside = false;
  return lines.map((line) => {
    const cut = cutLine(line, comments, inside);
    inside = cut.inside;
    return cut.parts;
  });
}

function cutLine(line: string, { line: marks, block }: Comments, begun: boolean): { parts: CodePart[]; inside: boolean } {
  const parts: CodePart[] = [];
  let inside = begun;
  let quote = "";
  let from = 0;
  const cut = (to: number, comment: boolean) => {
    if (to > from) parts.push({ text: line.slice(from, to), comment });
    from = to;
  };
  for (let at = 0; at < line.length; at += 1) {
    if (inside) {
      const end = line.indexOf(block![1], at);
      if (end < 0) break;
      at = end + block![1].length;
      cut(at, true);
      at -= 1;
      inside = false;
    } else if (quote) {
      if (line[at] === "\\") at += 1;
      else if (line[at] === quote) quote = "";
    } else if (block && line.startsWith(block[0], at)) {
      cut(at, false);
      inside = true;
      at += block[0].length - 1;
    } else if (marks.some((mark) => line.startsWith(mark, at) && (mark !== "#" || at === 0 || /\s/.test(line[at - 1]!)))) {
      cut(at, false);
      cut(line.length, true);
      return { parts, inside: false };
    } else if (/["'`]/.test(line[at]!)) {
      quote = line[at]!;
    }
  }
  cut(line.length, inside);
  return { parts: parts.length > 0 ? parts : [{ text: "", comment: inside }], inside };
}
