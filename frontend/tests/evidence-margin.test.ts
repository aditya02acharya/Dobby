import { describe, expect, it } from "vitest";
import { reachOf } from "@/views/job/evidence/margin";

const anchors = new Map([
  ["claim-1", [40]],
  ["claim-2", [300, 900]],
  ["claim-3", [1_500]],
  ["claim-4", []],
]);
const ids = ["claim-1", "claim-2", "claim-3", "claim-4", "claim-9"];

describe("reachOf", () => {
  it("draws a note only while one of its passages is on the screen", () => {
    expect(reachOf(ids, anchors, 200, 700)).toEqual({
      near: [{ id: "claim-2", anchor: 300 }],
      earlier: ["claim-1"],
      later: ["claim-3"],
    });
  });

  it("follows a claim to the next place that cites it", () => {
    expect(reachOf(ids, anchors, 600, 1_000).near).toEqual([{ id: "claim-2", anchor: 900 }]);
  });

  it("counts a claim that is cited above and below as earlier", () => {
    expect(reachOf(ids, anchors, 400, 800)).toMatchObject({ near: [], earlier: ["claim-1", "claim-2"] });
  });
});
