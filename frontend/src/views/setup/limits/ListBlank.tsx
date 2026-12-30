import { useState } from "react";
import { BlankButton } from "@/components/BlankButton";
import { Button } from "@/components/Button";
import { TextArea, Tick } from "@/components/Field";
import { Popover } from "@/components/Popover";
import { readSites } from "@/lib/sites";
import { list } from "@/lib/words";
import styles from "../Setup.module.css";

const NAMED = 3;

function inWords(names: readonly string[], none: string): string {
  if (names.length === 0) return none;
  const more = names.length - NAMED;
  return list([...names.slice(0, NAMED), ...(more > 0 ? [`${more} more`] : [])]);
}

export interface SitesBlankProps {
  label: string;
  value: readonly string[];
  /** What the blank says when the list is empty. */
  none: string;
  hint: string;
  onChange: (sites: string[]) => void;
}

/** A list of sites, written one on each line. */
export function SitesBlank({ label, value, none, hint, onChange }: SitesBlankProps) {
  return (
    <Popover title={label} hideTitle trigger={<BlankButton set aria-label={`${label}: ${inWords(value, none)}`}>{inWords(value, none)}</BlankButton>}>
      {(close) => (
        <SitesForm
          label={label}
          hint={hint}
          value={value}
          onSave={(sites) => {
            onChange(sites);
            close();
          }}
        />
      )}
    </Popover>
  );
}

function SitesForm({ label, hint, value, onSave }: Pick<SitesBlankProps, "label" | "hint" | "value"> & { onSave: (sites: string[]) => void }) {
  const [text, setText] = useState(value.join("\n"));
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <form
      className={styles.form}
      onSubmit={(event) => {
        event.preventDefault();
        const read = readSites(text);
        if ("problem" in read) setProblem(read.problem);
        else onSave(read.sites);
      }}
    >
      <TextArea label={label} hint={hint} rows={4} spellCheck={false} value={text} onChange={(event) => setText(event.target.value)} problem={problem} />
      <Button type="submit" size="lesser">
        Save the list
      </Button>
    </form>
  );
}

export interface ModelsBlankProps {
  value: readonly string[];
  models: readonly { ref: string; name: string; gateway_name: string }[];
  onChange: (refs: string[]) => void;
}

/** Models that jobs may use. None chosen means any of them. */
export function ModelsBlank({ value, models, onChange }: ModelsBlankProps) {
  const [query, setQuery] = useState("");
  const names = value.map((ref) => models.find((each) => each.ref === ref)?.name ?? ref);
  const words = inWords(names, "any model that is switched on");
  const shown = models.filter((each) => value.includes(each.ref) || `${each.name} ${each.gateway_name}`.toLowerCase().includes(query.toLowerCase()));
  return (
    <Popover title="Models that jobs may use" trigger={<BlankButton set aria-label={`Models that jobs may use: ${words}`}>{words}</BlankButton>}>
      <p className="quiet small">With none chosen, jobs may use any model that is switched on.</p>
      <input className={styles.filter} type="search" aria-label="Search models" placeholder="Search" value={query} onChange={(event) => setQuery(event.target.value)} />
      <div className={styles.ticks} role="group" aria-label="Models that jobs may use">
        {shown.map((each) => (
          <Tick
            key={each.ref}
            label={each.name}
            hint={each.gateway_name}
            checked={value.includes(each.ref)}
            onChange={(event) => onChange(event.target.checked ? [...value, each.ref] : value.filter((ref) => ref !== each.ref))}
          />
        ))}
      </div>
    </Popover>
  );
}
