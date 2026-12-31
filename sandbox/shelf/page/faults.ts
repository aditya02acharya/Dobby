/** What the page could not draw or say, by name. Together with what checks/look.ts sees it is
 *  `dobby.faults`, and a page with one in it is not handed over. */
export const faults: string[] = [];

export function fault(text: string): void {
  if (!faults.includes(text)) faults.push(text);
}

/** Does one part of the page. When it fails, it is named, and everything else goes on. */
export function part<Result>(name: string, act: () => Result): Result | undefined {
  try {
    return act();
  } catch (error) {
    fault(`${name}: ${error instanceof Error ? error.message : String(error)}`);
    return undefined;
  }
}
