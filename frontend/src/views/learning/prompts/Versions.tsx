import type { PromptVersion } from "@/api/contract";
import { useActivatePrompt } from "@/api/learning";
import { Button } from "@/components/Button";
import { Differences } from "@/components/Differences";
import { Problem } from "@/components/Said";
import { When } from "@/components/When";
import { compareTexts } from "@/lib/diff";
import { useRights } from "../rights";
import styles from "./Prompts.module.css";
import type { Prompt } from "./versions";
import { inUseWords, scoreWords } from "./versions";

const ORIGINS: Record<string, string> = { optimised: "Found by the optimiser", person: "Written by a person" };

export function Versions({ prompt, nameOf }: { prompt: Prompt; nameOf: (model: string) => string }) {
  const { owns } = useRights();
  const activate = useActivatePrompt();
  const use = (version: PromptVersion, model: string) => activate.mutate({ name: prompt.name, version: version.version, model });
  const { shipped, others } = prompt;
  const only = others.length === 0;
  return (
    <>
      <p>{inUseWords(prompt, nameOf)} A change counts from the next job on.</p>
      {activate.error && <Problem error={activate.error} />}
      {others.map((each) => {
        // Putting the shipped words in use for one model is how that model goes back to those of all.
        const [label, next] = each.active ? [each.model ? "Stop using it" : "Go back to the words Dobby came with", shipped] : ["Use this version", each];
        return (
          <Version key={`${each.version}${each.model}`} version={each} title={`Version ${each.version}${each.model ? `, only with ${nameOf(each.model)}` : ""}`}>
            <p>
              {ORIGINS[each.origin] ?? each.origin}, <When at={each.created_at} />. {scoreWords(each) ?? "It was not scored."} {each.origin === "person" && each.note}
            </p>
            {owns && (
              <Button size="lesser" busy={activate.isPending} onClick={() => use(next, each.model)}>
                {label}
              </Button>
            )}
            <Words summary="What it changes" open={each.active}>
              <Differences stretches={compareTexts(shipped.text, each.text)} />
            </Words>
          </Version>
        );
      })}
      <Version version={shipped} title={`Version ${shipped.version}, which Dobby came with`}>
        <Words summary="Its words" open={only}>
          {shipped.text}
        </Words>
      </Version>
      {!owns && !only && <p className="quiet small">Only an owner can put another version in use.</p>}
    </>
  );
}

function Version({ version, title, children }: { version: PromptVersion; title: string; children: React.ReactNode }) {
  return (
    <section className={styles.version} data-active={version.active || undefined} aria-label={title}>
      <h3>
        {title}
        {version.active && <span>In use</span>}
      </h3>
      {children}
    </section>
  );
}

function Words({ summary, open, children }: { summary: string; open: boolean; children: React.ReactNode }) {
  return (
    <details open={open}>
      <summary>{summary}</summary>
      <div className={styles.words}>{children}</div>
    </details>
  );
}
