import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { BriefLines } from "@/components/BriefLines";
import type { Line } from "@/lib/brief";
import { breakLine, countWritten, joinAbove, linesOf, pasteInto, requestOf } from "@/lib/brief";

const texts = (lines: readonly Line[]) => lines.map((line) => line.text);

describe("the lines of a brief", () => {
  it("starts with one line and keeps what was written", () => {
    expect(texts(linesOf(""))).toEqual([""]);
    expect(requestOf(linesOf("One\nTwo\nThree\nFour"))).toBe("One\nTwo\nThree\nFour");
    expect(countWritten(linesOf("One\nTwo"))).toBe(2);
  });

  it("breaks a line at the caret, and joins it again with a space", () => {
    const lines = linesOf("A paper with sources");
    const broken = breakLine(lines, lines[0]!.id, 7);
    expect(texts(broken.lines).slice(0, 2)).toEqual(["A paper", "with sources"]);
    expect(broken.caret.at).toBe(0);
    const joined = joinAbove(broken.lines, broken.caret.line)!;
    expect(joined.lines[0]!.text).toBe("A paper with sources");
    expect(joined.caret).toEqual({ line: lines[0]!.id, at: 8 });
  });

  it("joins nothing to the first line", () => {
    const lines = linesOf("One");
    expect(joinAbove(lines, lines[0]!.id)).toBeNull();
  });

  it("turns a pasted list into one requirement for each item, without its marks", () => {
    const lines = linesOf("");
    const pasted = pasteInto(lines, lines[0]!.id, 0, 0, "1. A slide deck\r\n2) Ten slides at most\n\n- Notes for each\n[ ] In French")!;
    expect(texts(pasted.lines).filter(Boolean)).toEqual(["A slide deck", "Ten slides at most", "Notes for each", "In French"]);
  });

  it("leaves a single pasted line, and a number that belongs to the text, alone", () => {
    const lines = linesOf("");
    expect(pasteInto(lines, lines[0]!.id, 0, 0, "just this")).toBeNull();
    expect(texts(pasteInto(lines, lines[0]!.id, 0, 0, "2027 budget\n3.5 percent growth")!.lines).slice(0, 2)).toEqual(["2027 budget", "3.5 percent growth"]);
  });
});

function Holder({ start = "" }: { start?: string }) {
  const [lines, setLines] = useState(() => linesOf(start));
  return <BriefLines lines={lines} onChange={setLines} />;
}

const line = (number: number) => screen.getByLabelText<HTMLTextAreaElement>(`Line ${number} of the brief`);

describe("BriefLines", () => {
  it("goes to the next line on Enter and back on Backspace", () => {
    render(<Holder start="One" />);
    line(1).focus();
    line(1).setSelectionRange(3, 3);
    fireEvent.keyDown(line(1), { key: "Enter" });
    expect(document.activeElement).toBe(line(2));
    fireEvent.change(line(2), { target: { value: "Two" } });
    line(2).setSelectionRange(0, 0);
    fireEvent.keyDown(line(2), { key: "Backspace" });
    expect(line(1).value).toBe("One Two");
    expect(document.activeElement).toBe(line(1));
  });

  it("leaves Enter alone while a word is being composed", () => {
    render(<Holder start="One" />);
    fireEvent.keyDown(line(1), { key: "Enter", isComposing: true });
    expect(line(1).value).toBe("One");
    expect(screen.queryByLabelText("Line 2 of the brief")).toBeNull();
  });
});
