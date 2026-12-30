import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import type { Limits, LimitsInput, OrganisationPolicy } from "@/api/contract";
import { LimitsSentence } from "@/components/LimitsSentence";
import { usuallyAllowed } from "@/lib/limits";
import { defaultLimits } from "../fixtures/build.ts";

function setUp(start: LimitsInput = {}, permissions: OrganisationPolicy["permissions"] = {}, defaults: Limits = defaultLimits) {
  const changed = vi.fn<(limits: LimitsInput) => void>();
  function Holder() {
    const [value, setValue] = useState(start);
    return (
      <LimitsSentence
        value={value}
        defaults={defaults}
        organisation={{ max_job_usd: "40.00", permissions }}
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

  it("does not promise to ask where the organisation lets jobs go ahead", () => {
    // The server's own defaults say nothing about permissions, and then the organisation's hold.
    const changed = setUp({}, { share: "allow" }, { ...defaultLimits, permissions: {} });
    const blank = screen.getByLabelText<HTMLSelectElement>("Outside actions");
    expect(blank.selectedOptions[0]!.textContent).toBe("follow my usual rules");
    fireEvent.change(blank, { target: { value: "ask" } });
    expect(changed.mock.lastCall![0].permissions).toEqual({ share: "ask", publish: "ask", spend: "ask" });
    expect(blank.selectedOptions[0]!.textContent).toBe("ask me");
  });

  it("limits sources to the files supplied", () => {
    const changed = setUp();
    fireEvent.change(screen.getByLabelText("Sources"), { target: { value: "supplied_only" } });
    expect(changed.mock.lastCall![0].source_mode).toBe("supplied_only");
  });
});

describe("what a new job may do", () => {
  it("follows the organisation where the defaults are silent", () => {
    expect(usuallyAllowed({ permissions: { change: "allow", spend: "deny" } }, { permissions: {} })).toEqual({
      inspect: "allow", draft: "allow", change: "allow", share: "ask", publish: "ask", spend: "deny",
    });
    expect(usuallyAllowed({ permissions: { share: "ask" } }, { permissions: { share: "allow", draft: "deny" } })).toMatchObject({ share: "ask", draft: "deny" });
  });
});
