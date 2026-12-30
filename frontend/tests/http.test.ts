import { describe, expect, it, vi } from "vitest";
import { api, ApiError, apiPath } from "@/api/http";

function answerWith(body: string, status = 200) {
  const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(new Response(status === 204 ? null : body, { status }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

describe("api", () => {
  it("escapes path parts, repeats lists and leaves out empty values", () => {
    expect(apiPath(["files", "a/b c"], { q: "", status: ["running", "paused"], limit: 0 })).toBe(
      "/api/files/a%2Fb%20c?status=running&status=paused&limit=0",
    );
  });

  it("gives the server's own words for a failure", async () => {
    answerWith(JSON.stringify({ error: { code: "conflict", message: "This changed.", detail: { now: 3 } } }), 409);
    await expect(api.get(["desk"])).rejects.toMatchObject({ status: 409, code: "conflict", message: "This changed.", detail: { now: 3 } });
  });

  it("says that Dobby is starting when the proxy answers for it", async () => {
    answerWith("<h1>502</h1>", 502);
    await expect(api.get(["desk"])).rejects.toMatchObject({ code: "unavailable" });
  });

  it("says so when nothing answers", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof globalThis.fetch>().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api.get(["desk"])).rejects.toBeInstanceOf(ApiError);
  });

  it("sends a file as it is", async () => {
    const fetch = answerWith("{}");
    const file = new Blob(["a\tb\n"]);
    await api.put(["files"], file, { query: { name: "a.txt", how: "pasted" } });
    const [address, sent] = fetch.mock.calls[0]!;
    expect(address).toBe("/api/files?name=a.txt&how=pasted");
    expect(sent?.body).toBe(file);
    expect(new Headers(sent?.headers).has("content-type")).toBe(false);
  });

  it("sends JSON with its key, and a form without a content type of our own", async () => {
    const fetch = answerWith("{}");
    await api.post(["jobs"], { request: "x" }, { idempotencyKey: "k1" });
    const json = new Headers(fetch.mock.calls[0]![1]?.headers);
    expect([json.get("content-type"), json.get("idempotency-key")]).toEqual(["application/json", "k1"]);
    answerWith("{}");
    const form = new FormData();
    const upload = answerWith("{}");
    await api.post(["files"], form);
    expect(new Headers(upload.mock.calls[0]![1]?.headers).has("content-type")).toBe(false);
  });

  it("returns nothing for an empty answer", async () => {
    answerWith("", 204);
    await expect(api.delete(["session"])).resolves.toBeUndefined();
  });
});
