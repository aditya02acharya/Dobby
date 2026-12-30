import { useState } from "react";
import type { Permission, Settings, SettingsInput, Verb } from "@/api/contract";
import { BlankChoice } from "@/components/Blank";
import { TextButton } from "@/components/Button";
import { mostAllowed, narrower, usuallyAllowed } from "@/lib/limits";
import { permissionWords } from "@/lib/words";
import styles from "../Setup.module.css";
import { useIsOwner } from "../OwnersOnly";
import { VERBS, within } from "./bounds";

const words: Record<Permission, string> = { allow: "Goes ahead", ask: "Asks first", deny: "Never does it" };

/** What has no effect outside Dobby. */
const isInside = (verb: Verb) => verb === "inspect" || verb === "draft";

/** Six kinds of effect, each in words, with the outer bound and what a new job starts with. */
export function PermissionTable({ settings, onChange }: { settings: Settings; onChange: (settings: SettingsInput) => void }) {
  const { organisation, defaults } = settings;
  const most = mostAllowed(organisation);
  const usual = usuallyAllowed(organisation, defaults);

  // Reading and drafting have no effect outside, and hardly anybody limits them. A limit that was set is shown.
  const owner = useIsOwner();
  const [all, setAll] = useState(false);
  const shown = VERBS.filter(({ verb }) => all || !isInside(verb) || usual[verb] !== "allow" || most[verb] !== "allow");

  const setCeiling = (verb: Verb, permission: Permission) =>
    onChange({
      ...settings,
      organisation: { ...organisation, permissions: { ...organisation.permissions, [verb]: permission } },
      // The start of a new job follows when the bound is drawn in, so that the two never disagree.
      defaults: { ...defaults, permissions: { ...defaults.permissions, [verb]: narrower(usual[verb], permission) } },
    });
  const setUsual = (verb: Verb, permission: Permission) =>
    onChange({ ...settings, defaults: { ...defaults, permissions: { ...defaults.permissions, [verb]: permission } } });

  return (
    <>
      <table className={styles.permissions}>
        <thead>
          <tr>
            <th scope="col">Kind of effect</th>
            <th scope="col">A new job</th>
            <th scope="col">Any job, at most</th>
          </tr>
        </thead>
        <tbody>
          {shown.map(({ verb, name, means }) => (
            <tr key={verb}>
              <th scope="row">
                {name}
                <span>{means}</span>
              </th>
              <td data-label="A new job">
                <BlankChoice
                  label={`${name}, in a new job`}
                  set
                  value={usual[verb]}
                  options={within(most[verb]).map((value) => ({ value, label: words[value] }))}
                  onChange={(permission) => setUsual(verb, permission)}
                />
              </td>
              <td data-label="Any job, at most">
                <BlankChoice
                  label={`${name}, in any job at most`}
                  set
                  value={most[verb]}
                  options={(["allow", "ask", "deny"] as const).map((value) => ({ value, label: permissionWords[value] }))}
                  onChange={(permission) => setCeiling(verb, permission)}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {owner && shown.length < VERBS.length && (
        <p className={styles.note}>
          <TextButton onClick={() => setAll(true)}>Limit reading and drafting too</TextButton>
        </p>
      )}
      <p className={`quiet ${styles.note}`}>
        One rule cannot be changed. When a job has read something private and something written by strangers, Dobby always asks
        before anything leaves, even where it may go ahead.
      </p>
    </>
  );
}
