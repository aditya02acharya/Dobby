import { getRouteApi, Link } from "@tanstack/react-router";
import { useState } from "react";
import type { PromptVersion } from "@/api/contract";
import { usePrompts } from "@/api/learning";
import { useModels } from "@/api/setup";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { modelName } from "@/lib/models";
import { useIsPhone } from "@/lib/useMediaQuery";
import learning from "../Learning.module.css";
import styles from "./Prompts.module.css";
import { Versions } from "./Versions";
import type { Prompt } from "./versions";
import { isChanged, isTool, promptsOf, standingWords } from "./versions";

const route = getRouteApi("/shell/learning");

export function Prompts() {
  const versions = usePrompts();
  return (
    <Loaded query={versions} reading="Reading the prompts">
      {(all) => <Listed versions={all} />}
    </Loaded>
  );
}

function Listed({ versions }: { versions: readonly PromptVersion[] }) {
  const { prompt: wanted } = route.useSearch();
  const phone = useIsPhone();
  const models = useModels().data ?? [];
  const [q, setQ] = useState("");
  const prompts = promptsOf(versions);
  // Beside the list there is always one open. On a phone it takes the place of the list.
  const open = prompts.find((each) => each.name === wanted) ?? (phone ? undefined : (prompts.find(isChanged) ?? prompts.find((each) => each.name === "lead") ?? prompts[0]));
  const matching = prompts.filter((each) => `${each.name} ${each.purpose}`.toLowerCase().includes(q.trim().toLowerCase()));

  return (
    <>
      {!(phone && open) && (
        <p className={learning.lead}>
          The words that Dobby gives its models. The optimiser tries other words on test cases and keeps what does better, and you can always go back.
        </p>
      )}
      <div className={styles.columns}>
        {!(phone && open) && (
          <div className={styles.lists}>
            <input type="search" aria-label="Search prompts" placeholder={`Search ${prompts.length} prompts`} value={q} onChange={(event) => setQ(event.target.value)} />
            <Names title="Doing and checking the work" prompts={matching.filter((each) => !isTool(each))} open={open} />
            <Names title="Tools, described to a model" prompts={matching.filter(isTool)} open={open} />
            {matching.length === 0 && <p>No prompt has these words in its name or purpose.</p>}
          </div>
        )}
        {open && (
          <article className={styles.open} aria-labelledby="open-prompt" key={open.name}>
            {phone && (
              <Link to="/learning" search={{ part: "prompts" }}>
                All prompts
              </Link>
            )}
            <h2 id="open-prompt">{open.purpose}</h2>
            <p className="quiet small">Its name is {open.name}.</p>
            <Versions prompt={open} nameOf={(ref) => modelName(ref, models)} />
          </article>
        )}
      </div>
    </>
  );
}

function Names({ title, prompts, open }: { title: string; prompts: readonly Prompt[]; open: Prompt | undefined }) {
  if (prompts.length === 0) return null;
  return (
    <Section title={title}>
      <ul className={styles.names}>
        {prompts.map((each) => (
          <li key={each.name}>
            <Link to="/learning" search={{ part: "prompts", prompt: each.name }} aria-current={each === open ? "true" : undefined}>
              {each.purpose}
              <span>{standingWords(each)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Section>
  );
}
