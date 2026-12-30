import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import type { LimitsInput } from "@/api/contract";
import { LimitsSentence } from "@/components/LimitsSentence";
import { defaultLimits } from "../fixtures/build.ts";

function setUp(start: LimitsInput = {}) {
  const changed = vi.fn<(limits: LimitsInput) => void>();
  function Holder() {
    const [value, setValue] = useState(start);
    return (
      <LimitsSentence
        value={value}
        defaults={defaultLimits}
        organisation={{ max_job_usd: "40.00" }}
        onChange={(next) => {
          changed(next);
          setValue(next);
        }}
      />
    );
  }
  render(<Holder />);
  return changed;
}

function write(label: string, text: string) {
  const blank = screen.getByLabelText(label);
  fireEvent.change(blank, { target: { value: text } });
  fireEvent.blur(blank);
}

describe("LimitsSentence", () => {
  it("sends only what differs from the defaults", () => {
    const changed = setUp();
    write("Spending limit in dollars", "8");
    expect(Object.keys(changed.mock.lastCall![0])).toEqual(["budget_usd"]);
    write("Spending limit in dollars", "12.00");
    expect(changed.mock.lastCall![0]).toEqual({});
  });

  it("refuses more than the organisation allows, and says so", () => {
    const changed = setUp();
    write("Spending limit in dollars", "50");
    expect(changed).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("$40.00");
  });

  it("does not offer to act without asking", () => {
    setUp();
    const offered = Array.from(screen.getByLabelText<HTMLSelectElement>("Outside actions").options, (option) => option.value);
    expect(offered).toEqual(["ask", "deny"]);
  });

  it("limits sources to the files supplied", () => {
    const changed = setUp();
    fireEvent.change(screen.getByLabelText("Sources"), { target: { value: "supplied_only" } });
    expect(changed.mock.lastCall![0].source_mode).toBe("supplied_only");
  });
});
