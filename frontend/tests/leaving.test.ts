import { afterEach, describe, expect, it, vi } from "vitest";
import { allowed, fileName, leave } from "@/lib/leaving";
import { Presses } from "@/lib/pressing";

describe("an address that a page wants to open", () => {
  const inFile = ["https://bank.example/terms?a=1&b=2", "tel:+44 (0)20-7946", "mailto:ann@a.example?subject=Hello", "http://plain.example/", "tel:*21*5#", "https://ann:secret@bank.example/", "javascript:alert(1)", "https://xn--bnk-qla.example/"];

  it("is opened when it stands in the file, however it is written there", () => {
    expect(allowed("HTTPS://BANK.example:443/terms?a=1&b=2", inFile)?.href).toBe("https://bank.example/terms?a=1&b=2");
    expect(allowed("mailto:ann@a.example?subject=Hello", inFile)?.protocol).toBe("mailto:");
    expect(allowed("tel:+44 (0)20-7946", inFile)?.protocol).toBe("tel:");
    expect(allowed("https://bänk.example/", inFile)?.hostname).toBe("xn--bnk-qla.example");
  });

  it.each([
    ["an address that a script made up", "https://bank.example/terms?a=1&b=3"],
    ["a longer host that begins like it", "https://bank.example.evil.example/terms?a=1&b=2"],
    ["a host with a letter of another alphabet", "https://bаnk.example/terms?a=1&b=2"],
    ["a name before the host", "https://bank.example@evil.example/terms?a=1&b=2"],
    ["credentials, even if they stand in the file", "https://ann:secret@bank.example/"],
    ["no encryption", "http://plain.example/"],
    ["a command for the telephone", "tel:*21*5#"],
    ["a script", "javascript:alert(1)"],
    ["a script behind a tab", "java\tscript:alert(1)"],
    ["a page in the address", "data:text/html,<script>alert(1)</script>"],
    ["no address", "bank.example/terms"],
  ])("is not opened: %s", (_, address) => expect(allowed(address, inFile)).toBeNull());

  it("is not opened when it is very long", () => {
    const long = `https://bank.example/${"a".repeat(2_000)}`;
    expect(allowed(long, [long])).toBeNull();
  });
});

describe("the name of a file that a page saves", () => {
  it.each([
    ["rain.csv", "rain.csv"],
    ["Plan für März (2).PDF", "Plan für März (2).pdf"],
    ["می‌خواهم.txt", "می‌خواهم.txt"],
    ["../../.ssh/keys.txt", "ssh-keys.txt"],
    ["setup.exe .png", "setup-exe.png"],
    ["bill\u202Egnp.exe.txt", "bill-gnp-exe.txt"],
    ["C:\\a\nb.svg", "C-a-b.svg"],
    [".csv", "file.csv"],
    [`${"a".repeat(300)}.json`, `${"a".repeat(80)}.json`],
  ])("%j becomes %j", (wanted, name) => expect(fileName(wanted)).toBe(name));

  it.each(["page.html", "page.svg.htm", "run.exe", "run.js", "a.png.bat", "mail.eml", "paper.docm", "csv", "a.csv ", ""])("%j is not saved", (wanted) => expect(fileName(wanted)).toBeNull());
});

const inFile = async () => ["https://bank.example/"];

describe("what is not done", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("is said, and nothing is opened, saved or copied", async () => {
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    const pressed = vi.spyOn(HTMLAnchorElement.prototype, "click").mockReturnValue();
    vi.stubGlobal("navigator", { clipboard: undefined });
    expect(await leave({ kind: "go", address: "https://evil.example/" }, inFile)).toMatch(/^Not opened: a page can only/);
    expect(await leave({ kind: "go", address: "https://bank.example/" }, async () => undefined)).toMatch(/^Not opened: Dobby could not look/);
    expect(await leave({ kind: "file", name: "a.html", bytes: new ArrayBuffer(1) }, inFile)).toMatch(/^Not saved: a page can save/);
    expect(await leave({ kind: "file", name: "a.csv", bytes: new ArrayBuffer(8 * 1024 * 1024 + 1) }, inFile)).toBe("Not saved: the file is larger than 8 MB.");
    expect(await leave({ kind: "copy", what: "words" }, inFile)).toBe("Not copied: the browser did not allow it.");
    expect(await leave({ kind: "copy", what: "a".repeat(1_000_001) }, inFile)).toBe("Not copied: it is too long.");
    expect(opened).not.toHaveBeenCalled();
    expect(pressed).not.toHaveBeenCalled();
  });
});

const begun = () => {
  const presses = new Presses();
  presses.opened(1, "secret");
  return presses;
};

describe("a press in the page", () => {
  it("is good for one thing, however often the page asks", () => {
    const presses = begun();
    presses.here(0);
    presses.inFrame("secret", 1_000);
    const done = Array.from({ length: 4_000 }, (_, at) => presses.use(true, 1_001 + at)).filter(Boolean);
    expect(done).toHaveLength(1);
    presses.inFrame("secret", 5_100);
    expect(presses.use(true, 5_101)).toBe(true);
  });

  it("counts only if the browser saw one", () => {
    const presses = begun();
    presses.inFrame("secret", 1_000);
    expect(presses.use(false, 1_001)).toBe(false);
  });

  it("is not one that the person made here before the page ran, whatever the page says", () => {
    const presses = begun();
    presses.here(1_000);
    presses.opened(1, "forged");
    presses.inFrame("forged", 1_001);
    expect(presses.use(true, 1_002)).toBe(false);
  });

  it("is over once something is pressed here, which may be the only one that the browser counts", () => {
    const presses = begun();
    presses.inFrame("secret", 1_000); // a finger that only moved the page
    presses.here(2_000);
    expect(presses.use(true, 2_001)).toBe(false);
  });

  it("is known in a page that the first one led to as well, once nobody pressed anything here", () => {
    const presses = begun();
    presses.here(1_000);
    expect(presses.use(true, 5_900)).toBe(false);
    expect(presses.use(true, 6_000)).toBe(true);
    expect(presses.use(true, 7_000)).toBe(false);
  });

  it("is told with another key in the next version", () => {
    const presses = begun();
    presses.here(1_000);
    presses.opened(2, "next");
    presses.inFrame("secret", 1_001);
    expect(presses.use(true, 1_002)).toBe(false);
    presses.inFrame("next", 1_003);
    expect(presses.use(true, 1_004)).toBe(true);
  });
});
