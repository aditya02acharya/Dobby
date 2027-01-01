import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Manuscript } from "@/components/Manuscript";
import { speaks } from "@/lib/speaks";
import { claim, claimMarks, passage } from "../fixtures/build.ts";

/** The words underlined for each claim, joined across formatting. */
function underlined(container: HTMLElement, number: number): string {
  const parts = container.querySelectorAll(`[data-claim~="${number}"][data-standing]`);
  return Array.from(parts, (part) => part.textContent).join("");
}

function draw(text: string, props: Partial<Parameters<typeof Manuscript>[0]> = {}) {
  return render(<Manuscript text={text} marks={claimMarks(text)} {...props} />).container;
}

describe("Manuscript", () => {
  it.each([
    ["plain words", "Buses ran late[^c1].", "Buses ran late"],
    ["words after an emoji", "🚌 Fine. Buses ran late[^c1].", "Buses ran late"],
    ["bold and italic words", "The **new** and *old* rate[^c1].", "The new and old rate"],
    ["a backslash escape", "It costs \\*about\\* 5[^c1].", "It costs *about* 5"],
    ["a character reference", "Fish &amp; chips cost &pound;5[^c1].", "Fish & chips cost £5"],
    ["a list item", "- one\n- two trams[^c1]", "two trams"],
    ["a line that goes on in a quotation", "> long words\n> go on[^c1]", "long words\ngo on"],
    ["accents outside the basic Latin letters", "Tŷ-draw and Łódź agree[^c1].", "Tŷ-draw and Łódź agree"],
  ])("underlines %s", (_, text, expected) => {
    const container = draw(text);
    // The list and quotation marks are not in the drawn text, so compare without line breaks.
    expect(underlined(container, 1).replaceAll("\n", " ")).toBe(expected.replaceAll("\n", " "));
  });

  it("underlines one cell of a table, and not its neighbour", () => {
    const container = draw("| A | B |\n|---|---|\n| 12 kW[^c1] | 14 kW |");
    expect(underlined(container, 1)).toBe("12 kW");
    expect(container.querySelector("table")).not.toBeNull();
  });

  it("gives words to send a button that takes them as they stand, and nothing around them", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const words = "Subject: *Keys*\n\nDear Ines,\nthe keys cost £5[^c1].";
    const container = draw(`Send this today.\n\n\`\`\`copy\n${words}\n\`\`\`\n\nKeep a copy.`);
    expect(container.querySelector("pre, code, em")).toBeNull();
    expect(screen.getByText(/the keys cost £5/).textContent).toBe("Subject: *Keys*\n\nDear Ines,\nthe keys cost £51.");
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("Subject: *Keys*\n\nDear Ines,\nthe keys cost £5.");
    expect(await screen.findByText("Copied")).toBeTruthy();
    vi.unstubAllGlobals();
  });

  it("offers no button for words that are still being written", () => {
    draw("```copy\nDear In", { drafting: true });
    expect(screen.getByText("Dear In")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("lets two claims share the same words", () => {
    const container = draw("Buses ran late[^c1][^c2].");
    expect(underlined(container, 1)).toBe("Buses ran late");
    expect(underlined(container, 2)).toBe("Buses ran late");
  });

  it("draws the worst standing when claims share words", () => {
    const container = draw("Buses ran late[^c1][^c2].", {
      claims: [claim(1, "", [passage(1, "a")]), claim(2, "", [passage(1, "b", { support: "contradicted" })])],
    });
    expect(container.querySelector("[data-standing]")?.getAttribute("data-standing")).toBe("wrong");
  });

  it("names each number by its claim and opens it", () => {
    const onClaim = vi.fn<(claim: number) => void>();
    draw("Buses ran late[^c1].", { claims: [claim(1, "", [passage(1, "a", { support: "overstated" })])], onClaim });
    fireEvent.click(screen.getByRole("button", { name: /^Statement 1\. This says more than its source/ }));
    expect(onClaim).toHaveBeenCalledWith(1);
  });

  it("says under the words, where there is no margin, what is wrong with them, and nothing of what holds", () => {
    const claims = [claim(1, "", [passage(1, "a")]), claim(2, "", [passage(1, "b", { support: "partial" })])];
    const text = "- One[^c1].\n- Two[^c2].\n\nThree[^c1].";
    const container = draw(text, { claims, says: speaks });
    expect([...container.querySelectorAll("li")].map((item) => item.textContent)).toEqual(["One1.", "Two2.2 The source supports only part of this."]);
    expect(draw(text, { claims }).textContent).not.toContain("only part");
  });

  it("says so as well of words to send, and of data", () => {
    const claims = [claim(1, "", [passage(1, "a", { support: "partial" })])];
    for (const block of ["```copy\nIt costs £5[^c1].\n```", "```Copy the letter\nIt costs £5[^c1].\n```", "```table\nA, B\nx, 5[^c1]\n```"]) {
      expect(draw(block, { claims, says: speaks }).textContent).toMatch(/1 The source supports only part of this\.$/);
    }
    expect(draw("```\nx[^c1]\n```", { claims, says: speaks }).textContent, "code cites nothing").not.toContain("only part");
  });

  it("shows HTML as text and never makes elements of it", () => {
    const container = draw('Before <img src=x onerror="alert(1)"> after\n\n<script>alert(1)</script>');
    expect(container.querySelector("img, script")).toBeNull();
    expect(container.textContent).toContain("<script>alert(1)</script>");
  });

  it("loads no images", () => {
    const container = draw("![A chart](https://example.org/track.png)");
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("A chart");
  });

  it("shows a stored picture, and never one from elsewhere", () => {
    const text = "![Bus](img/a%20bus.png) ![Spy](https://example.org/a.png) ![Data](data:image/png;base64,AA) ![Bad](100%.png)";
    const container = draw(text, { pictureAddress: (name) => `/api/pictures/${name}` });
    const shown = Array.from(container.querySelectorAll("img"), (image) => image.getAttribute("src"));
    expect(shown).toEqual(["/api/pictures/img/a bus.png", "/api/pictures/100%.png"]);
  });

  it("draws data as a table with a bar for each number", () => {
    const text = '```chart\ntype: bar\ntitle: Late\nunit: min\nsource: Records[^c1]\nRoute, 2026\n"Route 2, north", 1,000[^c2]\n```';
    const container = draw(text.replace("1,000", '"1,000"'));
    expect(container.querySelector("figcaption")?.textContent).toBe("Late (min)");
    expect(container.querySelector("tbody")?.textContent).toBe("Route 2, north1,0002");
    expect(container.querySelector<HTMLElement>("tbody [aria-hidden]")?.style.width).toBe("100%");
    expect(underlined(container, 2)).toBe("1,000");
    expect(underlined(container, 1)).toBe("Records");
  });

  it("makes no link of an address that runs code", () => {
    const container = draw("[a](javascript:alert(1)) [b](https://example.org)");
    const links = Array.from(container.querySelectorAll("a"), (link) => link.getAttribute("href"));
    expect(links.filter(Boolean)).toEqual(["https://example.org"]);
  });

  it("marks a person's wording", () => {
    const container = draw("Dobby wrote this.\n\nI wrote this.", { locked: [{ text: "I wrote this." }] });
    expect(container.querySelector("p[data-person]")?.textContent).toBe("I wrote this.");
  });

  it("starts headings below the page's own", () => {
    const container = draw("# Title\n\n## Part");
    expect(container.querySelector("h1")).toBeNull();
    expect(container.querySelector("h2")?.textContent).toBe("Title");
    expect(container.querySelector("h3")?.textContent).toBe("Part");
  });

  it("does not show half a marker while text is being written", () => {
    expect(draw("Buses ran late[^c", { marks: [], drafting: true }).textContent).toBe("Buses ran late");
  });
});
