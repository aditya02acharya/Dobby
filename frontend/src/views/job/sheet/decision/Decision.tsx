import type { ReactNode } from "react";
import type { Choice } from "@/api/contract";
import { Frame } from "../../bench/Frame";
import { Decide } from "../../digest/Decide";
import { DecisionSheet } from "./DecisionSheet";

/**
 * A choice in the middle, where the files are, with the source of any value beside it.
 */
export function Decision({ choice, bar, panel }: { choice: Choice; bar: ReactNode; panel: (content: ReactNode) => ReactNode }) {
  return (
    <Frame shape="decision" bar={bar}>
      <Decide />
      {panel(<DecisionSheet choice={choice} />)}
    </Frame>
  );
}
