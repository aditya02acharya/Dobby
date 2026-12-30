import { Zip, ZipDeflate } from "fflate";

// A folder that is handed over. One with a program in it is a project, and travels as one zip. Any
// other is just the files in it.

export interface InFolder {
  /** "shop/src/app.py" */
  path: string;
  file: File;
}

export interface Folder {
  name: string;
  files: InFolder[];
  /** Folders that were not taken: what a program can make again, or keeps for itself. */
  leftOut: string[];
}

/** Never anybody's documents, so they are not even opened. */
const REMADE = new Set([
  "node_modules", ".git", ".venv", "venv", "__pycache__", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
  ".next", ".nuxt", ".gradle", ".idea", ".terraform",
]);
/** Made by the program beside them, but good names for other things where there is none. */
const BUILT = new Set(["dist", "build", "target"]);
const PROGRAM = /(?:^|\/)(?:package\.json|pyproject\.toml|requirements\.txt|setup\.py|Cargo\.toml|go\.mod|pom\.xml|build\.gradle(?:\.kts)?|Makefile|composer\.json|Gemfile)$|\.(?:py|[cm]?[jt]sx?|java|kt|go|rs|c|cc|cpp|cs|rb|php|swift|scala)$/;

export const isProject = ({ files }: Folder): boolean => files.some(({ path }) => PROGRAM.test(path));

const partsBetween = (path: string) => path.split("/").slice(1, -1);

const builtIn = (path: string) => partsBetween(path).find((part) => BUILT.has(part));

/** A project without what it builds. */
export function sourceOf({ name, files, leftOut }: Folder): Folder {
  const without = new Set(files.map(({ path }) => builtIn(path)).filter((part) => part !== undefined));
  return { name, files: files.filter(({ path }) => !builtIn(path)), leftOut: [...leftOut, ...without] };
}

/** From a chooser, which gives every file with its path and no folders. */
export function foldersOf(chosen: readonly File[]): Folder[] {
  const folders = new Map<string, Folder>();
  for (const file of chosen) {
    const path = file.webkitRelativePath || file.name;
    const parts = path.split("/");
    const folder = folders.get(parts[0]!) ?? { name: parts[0]!, files: [], leftOut: [] };
    folders.set(folder.name, folder);
    const without = partsBetween(path).find((part) => REMADE.has(part));
    if (without) folder.leftOut = [...new Set([...folder.leftOut, without])];
    else if (!isLitter(parts.at(-1)!)) folder.files.push({ path, file });
  }
  return [...folders.values()];
}

/** What a file manager leaves behind. */
const isLitter = (name: string) => name === ".DS_Store" || name === "Thumbs.db";

/** What was dropped. Read it in the event itself: the browser forgets it right after. */
export function readDrop(data: DataTransfer): { files: File[]; folders: Promise<Folder>[] } {
  const entries = Array.from(data.items, (item) => (item.kind === "file" ? item.webkitGetAsEntry() : null));
  const directories = entries.filter((entry) => entry?.isDirectory) as FileSystemDirectoryEntry[];
  // A folder is among the files too, as something that cannot be read.
  const names = new Set(directories.map(({ name }) => name));
  return { files: Array.from(data.files).filter(({ name }) => !names.has(name)), folders: directories.map(walk) };
}

async function walk(directory: FileSystemDirectoryEntry): Promise<Folder> {
  const folder: Folder = { name: directory.name, files: [], leftOut: [] };
  // What cannot be read is named on the row, like what is left out on purpose.
  const without = (name: string) => () => {
    if (!folder.leftOut.includes(name)) folder.leftOut.push(name);
  };
  const into = async (from: FileSystemDirectoryEntry, path: string): Promise<void> => {
    const entries = await entriesOf(from);
    await Promise.all(
      entries.map(async (entry) => {
        const own = `${path}/${entry.name}`;
        if (entry.isDirectory) {
          if (REMADE.has(entry.name)) return without(entry.name)();
          return into(entry as FileSystemDirectoryEntry, own).catch(without(entry.name));
        }
        if (isLitter(entry.name)) return undefined;
        return fileOf(entry as FileSystemFileEntry).then((file) => {
          folder.files.push({ path: own, file });
        }, without(entry.name));
      }),
    );
  };
  await into(directory, directory.name).catch(without(directory.name));
  folder.files.sort((a, b) => (a.path < b.path ? -1 : 1));
  return folder;
}

const fileOf = (entry: FileSystemFileEntry) => new Promise<File>((resolve, reject) => entry.file(resolve, reject));

/** A reader gives a hundred at a time, and none when it is through. */
async function entriesOf(directory: FileSystemDirectoryEntry): Promise<FileSystemEntry[]> {
  const reader = directory.createReader();
  const all: FileSystemEntry[] = [];
  for (;;) {
    // oxlint-disable-next-line no-await-in-loop -- one reader gives its parts in turn
    const some = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
    if (some.length === 0) return all;
    all.push(...some);
  }
}

/** Packs a folder with its paths. One file at a time, so that the page can still be used meanwhile. */
export async function pack({ name, files }: Folder): Promise<File> {
  const parts: Uint8Array<ArrayBuffer>[] = [];
  let problem: Error | null = null;
  const zip = new Zip((error, part) => (error ? (problem = error) : parts.push(part)));
  for (const { path, file } of files) {
    const member = new ZipDeflate(path, { level: 6 });
    zip.add(member);
    // oxlint-disable-next-line no-await-in-loop -- all at once would hold the whole folder in memory
    member.push(new Uint8Array(await file.arrayBuffer()), true);
  }
  zip.end();
  if (problem) throw problem;
  return new File(parts, `${name}.zip`, { type: "application/zip" });
}
