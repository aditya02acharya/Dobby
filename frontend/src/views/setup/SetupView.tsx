import { getRouteApi } from "@tanstack/react-router";
import type { ComponentType } from "react";
import type { SetupPart } from "@/app/search";
import { useTitle } from "@/app/title";
import { Page } from "@/components/Page";
import { PartsHead } from "@/components/Tabs";
import { Connections } from "./connections/Connections";
import { Gateways } from "./gateways/Gateways";
import { LimitsPart } from "./limits/LimitsPart";
import { Models } from "./models/Models";
import { People } from "./people/People";
import { System } from "./system/System";

const route = getRouteApi("/shell/setup");

const PARTS: Record<SetupPart, { label: string; Content: ComponentType }> = {
  gateways: { label: "Gateways", Content: Gateways },
  models: { label: "Models", Content: Models },
  limits: { label: "Limits", Content: LimitsPart },
  people: { label: "People", Content: People },
  connections: { label: "Connections", Content: Connections },
  system: { label: "Health", Content: System },
};

/** Where models come from, what Dobby may do, who may use it, and whether everything works. */
export function SetupView() {
  const { part = "gateways" } = route.useSearch();
  const { label, Content } = PARTS[part];
  useTitle(`${label}, setup`);
  return (
    <Page wide>
      <PartsHead
        title="Setup"
        label="Parts of the setup"
        parts={[
          ...(Object.keys(PARTS) as SetupPart[]).map((each) => ({
            label: PARTS[each].label,
            link: { to: "/setup" as const, search: { part: each } },
            current: each === part,
          })),
          // What a person wants Dobby to know about them is there, so everybody has to find it.
          { label: "Learning", link: { to: "/learning" as const }, current: false },
        ]}
      />
      <Content />
    </Page>
  );
}
