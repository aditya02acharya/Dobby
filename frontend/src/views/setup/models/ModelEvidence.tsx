import { useState } from "react";
import type { Capability, ModelInfo, Settings } from "@/api/contract";
import { useEditModel, useProbeModel } from "@/api/setup";
import { useSession } from "@/api/session";
import { BlankChoice } from "@/components/Blank";
import { Button, TextButton } from "@/components/Button";
import { Problem, Said } from "@/components/Said";
import { When } from "@/components/When";
import { contextWords, priceWords } from "@/lib/models";
import { useIsOwner } from "../OwnersOnly";
import { ABILITIES, evidence } from "./ability";
import { FactsForm } from "./FactsForm";
import styles from "./Models.module.css";

/** What is known about one model and who says so, and what a person can add to it. */
export function ModelEvidence({ model, settings }: { model: ModelInfo; settings: Settings }) {
  const probe = useProbeModel();
  const edit = useEditModel();
  const owner = useIsOwner();
  const viewer = useSession().data?.person?.role === "viewer";
  const [editing, setEditing] = useState(false);
  const change = (next: Parameters<typeof edit.mutate>[0]["edit"]) => edit.mutate({ ref: model.ref, edit: next });
  const priceless = model.input_usd_per_million === null || model.output_usd_per_million === null;

  return (
    <div className={styles.evidence}>
      <p className="quiet small">
        {model.gateway_name} calls it {model.model_id}.{" "}
        {model.probed_at ? (
          <>
            Tested <When at={model.probed_at} as="afterVerb" />.
          </>
        ) : (
          "Dobby has not tested it yet."
        )}
      </p>

      <table className={styles.findings}>
        <thead>
          <tr>
            <th scope="col">Ability</th>
            <th scope="col">Gateway says</th>
            <th scope="col">Test found</th>
          </tr>
        </thead>
        <tbody>
          {ABILITIES.map(({ field, label }) => (
            <Finding key={field} label={label} capability={model[field]} />
          ))}
        </tbody>
      </table>
      {model.probe_notes.length > 0 && (
        <ul className={styles.notes}>
          {model.probe_notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
      {!viewer && (
        <p className={styles.test}>
          <Button size="lesser" busy={probe.isPending} onClick={() => probe.mutate(model.ref)}>
            {probe.isPending ? "Testing it" : model.probed_at ? "Test it again" : "Test it"}
          </Button>
          <span className="quiet small">About five short questions, which the gateway charges for.</span>
        </p>
      )}
      {probe.error && <Problem error={probe.error} />}

      <h3>Price and size</h3>
      {editing || (priceless && owner) ? (
        <FactsForm model={model} edit={edit} onDone={() => setEditing(false)} {...(!priceless && { onCancel: () => setEditing(false) })} />
      ) : (
        <>
          <p>
            {priceWords(model)}, for a million tokens. {contextWords(model)}.
          </p>
          <p className="quiet small">
            {priceless && !settings.defaults.allow_unknown_price && "It cannot work under a firm limit until an owner enters a price. "}
            {priceSources[model.price_provenance]} {contextSources[model.context_provenance]}
          </p>
          {owner && <TextButton onClick={() => setEditing(true)}>Change them</TextButton>}
        </>
      )}

      <details className={styles.help}>
        <summary>If it does not work well</summary>
        <fieldset className={styles.plain} disabled={!owner}>
          <p>
            Dobby gives it{" "}
            <BlankChoice
              label="Instructions"
              value={model.profile}
              options={[
                { value: "lean", label: "short instructions" },
                { value: "guided", label: "more guidance and smaller steps" },
              ]}
              onChange={(profile) => change({ profile })}
            />{" "}
            and talks to it through{" "}
            <BlankChoice
              label="Kind of request"
              value={model.wire}
              options={[
                { value: "chat", label: "chat completions" },
                { value: "responses", label: "the responses API" },
                { value: "messages", label: "Anthropic’s Messages API" },
              ]}
              onChange={(wire) => change({ wire })}
            />
            . {setBy[model.profile_provenance]}
          </p>
          <p>
            It makes{" "}
            <BlankChoice
              label="What it may make"
              value={model.makes_pages ? "pages" : "words"}
              options={[
                { value: "words", label: "texts, tables and files from data" },
                { value: "pages", label: "pages and drawings as well" },
              ]}
              onChange={(makes) => change({ makes_pages: makes === "pages" })}
            />
            . {model.makes_pages_provenance === "person" ? "An owner chose this." : !model.makes_pages && "Small models got pages wrong, and Dobby cannot tell that this one is large."}
          </p>
          {model.wire_provenance === "learned" && <p className="quiet small">Its gateway refused the other kind of request, so Dobby changed over by itself.</p>}
          {owner && (
            <TextButton onClick={() => change({ enabled: !model.enabled })}>
              {model.enabled ? "Switch it off, so that no job can use it" : "Switch it on"}
            </TextButton>
          )}
        </fieldset>
      </details>
      {edit.isPending && <Said>Saving</Said>}
      {edit.error && !editing && <Problem error={edit.error} />}
    </div>
  );
}

function Finding({ label, capability }: { label: string; capability: Capability }) {
  const { said, found, disagree } = evidence(capability);
  return (
    <tr data-disagree={disagree || undefined}>
      <th scope="row">{label}</th>
      <td>
        {said ?? <span className="quiet">Nothing</span>}
        {said !== null && capability.said_by === "catalog" && <span className={styles.aside}>from a public list</span>}
      </td>
      <td>
        {found ?? <span className="quiet">Not tested</span>}
        {capability.provenance === "learned" && <span className={styles.aside}>seen in use{capability.note && `: ${capability.note}`}</span>}
      </td>
    </tr>
  );
}

type Sources = Record<ModelInfo["price_provenance"], string>;

const priceSources: Sources = {
  gateway: "The gateway publishes this price.",
  catalog: "This price is from a public list. Compare it with your contract.",
  probe: "",
  learned: "",
  person: "An owner entered this price.",
  unknown: "",
};

const contextSources: Sources = {
  gateway: "It also says how much the model reads.",
  catalog: "How much it reads is from a public list.",
  probe: "",
  learned: "How much it reads was seen in use.",
  person: "An owner entered how much it reads.",
  unknown: "",
};

/** Who settled how much guidance it gets. */
const setBy: Sources = {
  gateway: "",
  catalog: "",
  probe: "The test suggested how much guidance it needs.",
  learned: "",
  person: "An owner chose how much guidance it gets.",
  unknown: "",
};
