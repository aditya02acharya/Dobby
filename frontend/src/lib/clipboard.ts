/** False when the browser refuses, or offers no clipboard, as it does when Dobby is opened by plain http from another computer. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

/** False as with text, and for what is no PNG. */
export async function copyPicture(png: ArrayBuffer): Promise<boolean> {
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": new Blob([png], { type: "image/png" }) })]);
    return true;
  } catch {
    return false;
  }
}
