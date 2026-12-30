import { getRouteApi } from "@tanstack/react-router";
import type { ComponentType } from "react";
import type { LearningPart } from "@/app/search";
import { useTitle } from "@/app/title";
import { Page } from "@/components/Page";
import { PartsHead } from "@/components/Tabs";
import { Lessons } from "./lessons/Lessons";
import { Preferences } from "./memory/Preferences";
import { Prompts } from "./prompts/Prompts";
import { TrackRecord } from "./record/TrackRecord";

const route = getRouteApi("/shell/learning");

const PARTS: Record<LearningPart, { label: string; Content: ComponentType }> = {
  memory: { label: "Preferences", Content: Preferences },
  lessons: { label: "Lessons", Content: Lessons },
  prompts: { label: "Prompts", Content: Prompts },
  record: { label: "Track record", Content: TrackRecord },
};

/** What Dobby goes by from one job to the next, and how well its jobs have gone. */
export function LearningView() {
  const { part = "memory" } = route.useSearch();
  const { label, Content } = PARTS[part];
  useTitle(`${label}, learning`);
  return (
    <Page wide>
      <PartsHead
        title="Learning"
        label="Parts of what was learned"
        parts={(Object.keys(PARTS) as LearningPart[]).map((each) => ({
          label: PARTS[each].label,
          link: { to: "/learning", search: { part: each } },
          current: each === part,
        }))}
      />
      <Content />
    </Page>
  );
}
