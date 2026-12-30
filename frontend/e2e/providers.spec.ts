import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { accessible, fits } from "./checks.ts";
import { paste } from "./paste.ts";
import { open, type Scene } from "./scene.ts";

// None of these keys is real, and nothing here reaches a provider.

const add = async (page: Page, scene?: Scene) => {
  await open(page, "/setup", scene);
  await page.getByRole("button", { name: "Add a gateway" }).click();
  return page.getByRole("dialog");
};
const connect = (page: Page) => page.getByRole("button", { name: /^Connect to .* and test it$/ }).click();
const doesNotTrain = (page: Page) => page.getByRole("radio", { name: /^No, not under my agreement/ }).check();

/** The body of the request that stores a gateway. */
const stored = (page: Page) =>
  page.waitForRequest((request) => ["POST", "PUT"].includes(request.method()) && /\/api\/gateways(\/gw_\w+)?$/.test(request.url())).then((request) => request.postDataJSON() as Record<string, unknown>);

for (const theme of ["light", "dark"] as const) {
  test(`every step of adding a provider is accessible and fits, ${theme}`, async ({ page }) => {
    const form = await add(page, { theme });
    await accessible(page);
    await paste(page, "0123456789abcdef");
    await expect(form.getByText("Not sure whose this is.")).toBeVisible();
    await accessible(page);
    await form.getByRole("radio", { name: "Another gateway" }).check();
    await form.getByRole("radio", { name: /Microsoft Entra ID/ }).check();
    await connect(page);
    await expect(form.getByText("Enter the application (client) id.")).toBeVisible();
    await form.getByText("Name and headers").click();
    await form.getByRole("button", { name: "Add a secret header" }).click();
    await accessible(page);
    await fits(page);

    await add(page, { theme });
    await paste(page, "sk-ant-api03-made-up-9z8y");
    await doesNotTrain(page);
    await accessible(page);
    await connect(page);
    await expect(page.getByRole("heading", { name: "Anthropic is connected" })).toBeVisible();
    await accessible(page);
    await fits(page);

    for (const part of ["gateways", "system"]) {
      await open(page, `/setup?part=${part}`, { scenario: "company", theme });
      await expect(page.getByText("The client secret ends in 12 days").first()).toBeVisible();
      await accessible(page);
      await fits(page);
    }
  });
}

test("a pasted key is recognised, sent only when the person says so, and never shown", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => request.method() !== "GET" && asked.push(new URL(request.url()).pathname));
  const form = await add(page);
  await paste(page, "sk-ant-api03-made-up-9z8y");
  await expect(form.getByRole("status")).toBeFocused();
  await expect(form.getByRole("status")).toHaveText("This looks like an Anthropic API key. The key ends in 9z8y.");
  await expect(form.getByText("The key goes to api.anthropic.com, and nowhere else.")).toBeVisible();
  await connect(page);
  await expect(form.getByText("Say what this service does with your data.")).toBeVisible();
  expect(asked).toEqual(["/api/gateways/recognise"]);

  await doesNotTrain(page);
  const sent = stored(page);
  await connect(page);
  expect(await sent).toMatchObject({ preset: "anthropic", api_key: "sk-ant-api03-made-up-9z8y", no_training: true });
  await expect(page.getByRole("heading", { name: "Anthropic is connected" })).toBeVisible();
  await expect(form.getByText("6 models found.")).toBeVisible();

  await form.getByRole("combobox", { name: /Model to try/ }).click();
  await page.getByRole("option", { name: /Heron Large/ }).click();
  await form.getByRole("button", { name: "Ask it now" }).click();
  await expect(form.getByText("Heron Large answered a small question.")).toBeVisible();
  await expect(form.getByText("It used a tool when it was asked to.")).toBeVisible();

  // The new provider judges what the old one writes.
  await form.getByRole("combobox", { name: /judges the evidence/ }).click();
  await page.getByRole("group", { name: /^Anthropic/ }).getByRole("option", { name: /Quarry 2/ }).click();
  await expect(form.getByRole("combobox", { name: "Model that judges the evidence: Quarry 2 at Anthropic" })).toBeVisible();
  await form.getByRole("button", { name: "Done" }).click();

  await expect(page.getByRole("listitem").filter({ hasText: "https://api.anthropic.com/v1" })).toContainText("Working.");
  await page.getByRole("button", { name: "Change Anthropic" }).click();
  await expect(page.getByRole("dialog").getByText(/key ends in 9z8y/)).toBeVisible();
  await expect(page.getByLabel("Anthropic key")).toHaveValue("");
  expect(await page.content()).not.toContain("sk-ant-api03");
});

test("what is typed by hand is hidden, unless it is an address", async ({ page }) => {
  const form = await add(page);
  const field = form.getByLabel("Paste a key, an address or a key file");
  await field.fill("sk-ant-api03-typed");
  await expect(field).toHaveCSS("-webkit-text-security", "disc");
  await field.fill("https://api.mistral.ai/v1");
  await expect(field).toHaveCSS("-webkit-text-security", "none");
  await field.press("Enter");
  await expect(form.getByText("This looks like an address of Mistral.")).toBeVisible();
  await expect(form.getByLabel("Mistral key")).toBeVisible();
});

test("an AWS key is completed with its secret and region, and a wrong region is explained", async ({ page }) => {
  const form = await add(page);
  await paste(page, "AKIAMADEUPFORATEST00");
  await form.getByLabel("Secret access key").fill("made/up/secret");
  await form.getByLabel("AWS region").fill("us-west-9");
  await doesNotTrain(page);
  const sent = stored(page);
  await connect(page);
  expect(await sent).toMatchObject({ base_url: "", place: { region: "us-west-9" }, sign_in: { method: "aws", access_key_id: "AKIAMADEUPFORATEST00", secret_access_key: "made/up/secret" } });
  await expect(form.getByRole("alert")).toContainText("Check the region in the address");
  // It is corrected here. Another server needs the secret again, because it was meant for the first.
  await form.getByLabel("Address").fill("https://bedrock-mantle.eu-west-1.api.aws/v1");
  await form.getByRole("button", { name: "Save and test it" }).click();
  await expect(form.getByText(/^Enter it again\./)).toBeVisible();
  await form.getByLabel("Secret access key").fill("made/up/secret");
  await form.getByRole("button", { name: "Save and test it" }).click();
  await expect(page.getByRole("heading", { name: "Amazon Bedrock is connected" })).toBeVisible();
});

test("the file of a service account is enough", async ({ page }) => {
  const form = await add(page);
  const file = { type: "service_account", project_id: "calder-valley-321", client_email: "dobby@calder.example", private_key: "made up" };
  await form.getByLabel("Choose a file").setInputFiles({ name: "key.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(file)) });
  await expect(form.getByText("This looks like the key of a Google Cloud service account.")).toBeVisible();
  await expect(form.getByLabel("Project id")).toHaveValue("calder-valley-321");
  await doesNotTrain(page);
  await connect(page);
  await expect(form.getByText("Google gave a token, valid for 60 minutes.")).toBeVisible();
  await expect(form.getByLabel("Name of the model")).toBeVisible();
});

test("a deployment that does not exist is said to be missing, and can be left out", async ({ page }) => {
  const form = await add(page);
  await paste(page, "https://calder.openai.azure.com/ 0123456789abcdef0123456789abcdef");
  await expect(form.getByText("This looks like an address of Azure OpenAI or Microsoft Foundry, with a key.")).toBeVisible();
  await doesNotTrain(page);
  await connect(page);
  await form.getByLabel("Name of the deployment").fill("missing-gpt");
  await form.getByRole("button", { name: "Add it and try it" }).click();
  await expect(form.getByText(/has no deployment named “missing-gpt”/)).toBeVisible();
  await form.getByRole("button", { name: "Switch it off" }).click();
  await expect(form.getByText("missing-gpt is switched off")).toBeVisible();
  await form.getByRole("button", { name: "Done" }).click();

  await page.getByRole("link", { name: "Models", exact: true }).click();
  await page.getByRole("button", { name: /^Add a model of Azure/ }).click();
  await expect(page.getByLabel("Name of the deployment")).toBeVisible();
});

test("a company gateway is signed in to with Microsoft Entra ID", async ({ page }) => {
  const form = await add(page);
  await paste(page, "https://ai.caldervalley.example/openai/v1");
  await form.getByRole("radio", { name: /Microsoft Entra ID/ }).check();
  await form.getByLabel("Tenant id").fill("caldervalley.example");
  await form.getByLabel("Application id").fill("00001111-aaaa-2222-bbbb-3333cccc4444");
  await form.getByLabel("Client secret").fill("an-old-secret");
  await form.getByLabel("Scope").fill("api://dobby-gateway");
  await doesNotTrain(page);
  await form.getByText("Name and headers").click();
  await form.getByRole("button", { name: "Add a secret header" }).click();
  await form.getByLabel("Name of the header").fill("Ocp-Apim-Subscription-Key");
  await form.getByLabel("Its value").fill("made-up-subscription");
  await expect(form.getByText(/The secret goes only to login\.microsoftonline\.com/)).toBeVisible();
  await connect(page);
  await expect(form.getByRole("alert")).toContainText("The client secret has ended.");

  await form.getByLabel("Client secret").fill("a-new-secret");
  const sent = stored(page);
  await form.getByRole("button", { name: "Save and test it" }).click();
  // The header is stored, so its value is not sent again.
  expect(await sent).toMatchObject({ api_key: null, secret_headers: { "Ocp-Apim-Subscription-Key": null }, sign_in: { method: "entra", client_secret: "a-new-secret" } });
  for (const step of ["Entra gave a token, valid for 61 minutes.", "The gateway accepted it.", "6 models found."]) await expect(form.getByText(step)).toBeVisible();
});

test("health says why a gateway got no new token, and only then", async ({ page }) => {
  await open(page, "/setup?part=system", { scenario: "company" });
  const part = page.getByRole("region", { name: "Signing in to gateways" });
  await expect(part.getByText(/No new token at 10:32\..*AADSTS7000222/)).toBeVisible();
  await expect(part.getByText("The client secret ends in 12 days", { exact: false })).toBeVisible();
  await expect(part.getByText(/Last token/)).toHaveCount(0);
});

test("a key does not follow a gateway to another address", async ({ page }) => {
  await open(page, "/setup");
  await page.getByRole("button", { name: "Change House gateway" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("Address").fill("https://elsewhere.example/v1");
  await form.getByRole("button", { name: "Save and test it" }).click();
  await expect(form.getByText(/^Enter it again\. A stored secret goes only to the server/)).toBeVisible();
});
