import type { FormEvent } from "react";
import { useState } from "react";
import type { DeliverableKind, Kept, KeptWrite } from "@/api/contract";
import { useSaveKept } from "@/api/learning";
import { kindWords, list } from "@/lib/words";
import { Button } from "./Button";
import { Choices, TextArea, Tick } from "./Field";
import styles from "./KeptForm.module.css";
import { Problem } from "./Said";

const LONGEST = 200;
const KINDS = Object.keys(kindWords) as DeliverableKind[];

export interface KeptFormProps {
  /** One that is kept already, to change. */
  kept?: Kept;
  /** The words to begin with, and the job beside which they stand. */
  from?: { text: string; job: string };
  onDone: () => void;
}

/** A sentence for later jobs. Which kinds of work it is for is asked last, because most are for all. */
export function KeptForm({ kept, from, onDone }: KeptFormProps) {
  const save = useSaveKept();
  const [text, setText] = useState(kept?.text ?? from?.text ?? "");
  const [about, setAbout] = useState<Kept["about"]>(kept?.about ?? "result");
  const [kinds, setKinds] = useState<readonly DeliverableKind[]>(kept?.kinds ?? []);
  const words = text.trim();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const write: KeptWrite = { text: words, about, kinds: [...kinds], ...(from && { job_id: from.job }) };
    save.mutate({ ...(kept && { id: kept.id }), write }, { onSuccess: onDone });
  };
  return (
    <form className={styles.form} onSubmit={submit}>
      <TextArea
        label="What later jobs should go by"
        hint="One sentence that makes sense on its own. Such as: Write dates as 4 January 2027."
        required
        value={text}
        problem={words.length > LONGEST ? `${words.length} characters, and ${LONGEST} are the most.` : null}
        onChange={(event) => setText(event.target.value)}
      />
      <Choices
        legend="What it is about"
        value={about}
        options={[
          { value: "result", label: "What the result should be like" },
          { value: "method", label: "How Dobby should work" },
        ]}
        onChange={setAbout}
      />
      <details className={styles.kinds}>
        <summary>{kinds.length === 0 ? "For every kind of work" : `Only for: ${list(kinds.map((each) => kindWords[each]))}`}</summary>
        <fieldset>
          <legend className="visually-hidden">Only for these kinds of work</legend>
          {KINDS.map((kind) => (
            <Tick
              key={kind}
              label={kindWords[kind]}
              checked={kinds.includes(kind)}
              onChange={(event) => setKinds(event.target.checked ? [...kinds, kind] : kinds.filter((each) => each !== kind))}
            />
          ))}
        </fieldset>
      </details>
      {save.error && <Problem error={save.error} />}
      <Button type="submit" look="ink" busy={save.isPending} disabled={words === "" || words.length > LONGEST}>
        {kept ? "Save it" : "Keep it"}
      </Button>
    </form>
  );
}
