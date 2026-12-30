import { getRouteApi } from "@tanstack/react-router";
import type { ComponentType } from "react";
import type { SetupPart } from "@/app/search";
import { useTitle } from "@/app/title";
import { Page } from "@/components/Page";
import { PartsHead } from "@/components/Tabs";
import { Connections } from "./connections/Connections";
import { Gateways } from "./gateways/Gateways";
import { KeptPart } from "./kept/KeptPart";
import { LimitsPart } from "./limits/LimitsPart";
import { Models } from "./models/Models";
import { Prompts } from "./models/prompts/Prompts";
import { TrackRecord } from "./models/record/TrackRecord";
import { People } from "./people/People";
import styles from "./Setup.module.css";
import { System } from "./system/System";

const route = getRouteApi("/shell/setup");

interface Part {
  label: string;
  Content: ComponentType;
  /** Reached from another part, which stays marked as the one that is open. */
  under?: SetupPart;
}

const PARTS: Record<SetupPart, Part> = {
  gateways: { label: "Gateways", Content: Gateways },
  models: { label: "Models", Content: Models },
  record: { label: "Track record", Content: TrackRecord, under: "models" },
  prompts: { label: "Prompts", Content: Prompts, under: "models" },
  limits: { label: "Limits", Content: LimitsPart },
  kept: { label: "Kept for later jobs", Content: KeptPart },
  people: { label: "People", Content: People },
  connections: { label: "Connections", Content: Connections },
  system: { label: "Health", Content: System },
};

/** Where models come from, what Dobby may do, who may use it, and whether everything works. */
export function SetupView() {
  const { part = "gateways" } = route.useSearch();
  const { label, Content, under } = PARTS[part];
  useTitle(`${label}, setup`);
  return (
    <Page wide>
      <PartsHead
        title="Setup"
        label="Parts of the setup"
        parts={(Object.keys(PARTS) as SetupPart[])
          .filter((each) => !PARTS[each].under)
          .map((each) => ({
            label: PARTS[each].label,
            link: { to: "/setup", search: { part: each } },
            current: each === (under ?? part),
          }))}
      />
      {under && <h2 className={styles.under}>{label}</h2>}
      <Content />
    </Page>
  );
}
