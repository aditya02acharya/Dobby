import type { Page } from "@playwright/test";

/** Pastes into the field for keys and addresses, as a person does, and not by typing. */
export async function paste(page: Page, text: string): Promise<void> {
  await page.getByLabel("Paste a key, an address or a key file").evaluate((field, words) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData("text", words);
    field.dispatchEvent(new ClipboardEvent("paste", { clipboardData, bubbles: true, cancelable: true }));
  }, text);
}
