import type { ReactNode } from "react";
import type { ConnectionTool, Verb } from "@/api/contract";
import { useEditConnectionTool } from "@/api/setup";
import { BlankChoice } from "@/components/Blank";
import { Button, TextButton } from "@/components/Button";
import { Differences } from "@/components/Differences";
import { Problem } from "@/components/Said";
import { compareTexts } from "@/lib/diff";
import { useIsOwner } from "../OwnersOnly";
import styles from "./Connections.module.css";
import { parameterChanges, parametersOf } from "./schema";

const verbs: { value: Verb; label: string }[] = [
  { value: "inspect", label: "reading" },
  { value: "draft", label: "drafting" },
  { value: "change", label: "changing something" },
  { value: "share", label: "sharing" },
  { value: "publish", label: "publishing" },
  { value: "spend", label: "spending" },
];

const parts: Record<string, string> = {
  description: "What it says it does",
  input_schema: "What it is given",
  annotations: "What it claims about its effects",
};

export type ToolState = "new" | "changed" | "accepted";

export const stateOf = (tool: ConnectionTool): ToolState => (tool.changed ? "changed" : tool.accepted ? "accepted" : "new");

/** One tool as its server defines it. What is accepted is this definition, and no later one. */
export function ToolReview({ connection, tool }: { connection: string; tool: ConnectionTool }) {
  const edit = useEditConnectionTool();
  const state = stateOf(tool);
  const change = (next: Parameters<typeof edit.mutate>[0]["edit"]) => edit.mutate({ connection, tool: tool.name, edit: next });
  const owner = useIsOwner();
  const effect = (
    <p>
      Dobby treats it as{" "}
      <BlankChoice label={`Kind of effect of ${tool.name}`} set={tool.accepted} value={tool.verb} options={verbs} onChange={(verb) => change({ verb })} />.
    </p>
  );
  // It was read when it was accepted. If it changes, all of it is shown again.
  if (state === "accepted") {
    return (
      <li className={styles.used}>
        <h4>{tool.name}</h4>
        {effect}
        {owner && (
          <TextButton aria-label={`Stop using it: ${tool.name}`} onClick={() => change({ accepted: false })}>
            Stop using it
          </TextButton>
        )}
        {edit.error && <Problem error={edit.error} />}
      </li>
    );
  }
  // The comparison shows the whole of the new description.
  const redescribed = tool.changes.some(({ field }) => field === "description");
  return (
    <li className={styles.tool} data-state={state}>
      <div>
        <h4>{tool.name}</h4>
        {!redescribed && <p>“{tool.description || "It has no description."}”</p>}
        <p className="quiet small">{tool.claims} Nobody has checked this.</p>
        {state === "changed" && (
          <div className={styles.changes}>
            <dl>
              {tool.changes.map(({ field, before, after }) => (
                <div key={field}>
                  <dt>{parts[field] ?? field}</dt>
                  <dd>
                    <DefinitionChange before={before} after={after} given={field === "input_schema"} />
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        )}
        <Given tool={tool} open={state === "new"} />
        {edit.error && <Problem error={edit.error} />}
      </div>
      <div className={styles.decide}>
        {effect}
        {owner && (
          <Button size="lesser" busy={edit.isPending} onClick={() => change({ accepted: true, definition_hash: tool.definition_hash })}>
            {state === "changed" ? "Accept this new version" : "Let Dobby use it"}
          </Button>
        )}
      </div>
    </li>
  );
}

function DefinitionChange({ before, after, given }: { before: string; after: string; given: boolean }) {
  const parameters = given ? parameterChanges(before, after) : [];
  if (parameters.length === 0) return <Differences stretches={compareTexts(before, after)} />;
  return (
    <ul>
      {parameters.map((each) => (
        <li key={each.name}>
          <strong>{each.name}</strong>: {each.before === "" && "new. "}
          {each.after === "" && "gone. "}
          <Differences stretches={compareTexts(each.before, each.after)} />
        </li>
      ))}
    </ul>
  );
}

function Given({ tool, open }: { tool: ConnectionTool; open: boolean }): ReactNode {
  const parameters = parametersOf(tool.input_schema);
  if (parameters.length === 0) return <p className="quiet small">It is given nothing.</p>;
  return (
    <details className={styles.given} open={open || undefined}>
      <summary>{`${open ? "What" : "All that"} it is given: ${parameters.map((each) => each.name).join(", ")}`}</summary>
      <dl>
        {parameters.map((each) => (
          <div key={each.name}>
            <dt>{each.name}</dt>
            <dd>
              {each.kind}
              {!each.required && " (optional)"}
              {each.description && <span className="quiet">. {each.description}</span>}
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
