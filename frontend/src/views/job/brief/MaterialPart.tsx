import { useState } from "react";
import type { Material } from "@/api/contract";
import { fileUrl } from "@/api/files";
import { useNotHere } from "@/api/learning";
import { useChangeMaterial } from "@/api/materials";
import { TextButton } from "@/components/Button";
import { Tick } from "@/components/Field";
import { AddFiles } from "@/components/material/AddFiles";
import { handTo, isProgram } from "@/components/material/handing";
import material from "@/components/material/Material.module.css";
import { Opened } from "@/components/material/Opened";
import { troublesOf } from "@/components/material/trouble";
import { Troubles } from "@/components/material/Troubles";
import { UseBlank } from "@/components/material/UseBlank";
import { Problem } from "@/components/Said";
import { useProof } from "../proof";
import styles from "./Brief.module.css";
import { toldAt } from "./Instruct";

const inPlace = ({ replaced_by: other }: Material) => other === null;

/** What was not read stands above the lines, because the work goes on without it. */
export function NotRead() {
  const { materials } = useProof().job;
  const troubled = materials.filter(inPlace).flatMap((item) => {
    const troubles = troublesOf({ ...item, receipt: { ...item.receipt, secrets: [] } });
    return troubles.length > 0 ? [{ item, troubles }] : [];
  });
  if (troubled.length === 0) return null;
  return (
    <ul className={styles.notRead} aria-label="Not read">
      {troubled.map(({ item, troubles }) => (
        <li key={item.letter}>
          {`${item.letter}, ${item.path}: `}
          <Troubles of={troubles} />
        </li>
      ))}
    </ul>
  );
}

/** Everything that was handed over, and the way to add more. What is added is sent with the words under the brief. */
export function MaterialPart() {
  const { job, mayAct, open } = useProof();
  // The field under the brief takes the first file.
  if (job.materials.length === 0) return null;
  const hand = handTo(toldAt(job.id));
  return (
    <section className={styles.part} aria-label="Material">
      <h3>
        Material
        {mayAct && (
          <AddFiles hand={hand} words="Add" folders={false} onAdded={() => open("instruct")} />
        )}
      </h3>
      <ul className={styles.material}>
        {job.materials.map((item) => (
          <Row key={item.letter} item={item} />
        ))}
      </ul>
    </section>
  );
}

function Row({ item }: { item: Material }) {
  const { job, mayAct, ended, open: openPanel } = useProof();
  const [open, setOpen] = useState(false);
  const change = useChangeMaterial(job.id);
  const { letter, path, use, use_origin: origin, covered } = item;
  const set = (more: Omit<Parameters<typeof change.mutate>[0], "letter">) => change.mutate({ letter, ...more });
  const canChange = mayAct && !ended;
  // A fault in code is looked for with programs, and trying the repair shows more than reading.
  const wasRepaired = use === "change" && covered.by_program && job.deliverables.some(({ kind, base }) => kind === "software" && base === letter);
  const partly = ended && use !== "look" && covered.shown < covered.of && !wasRepaired;
  if (!inPlace(item)) {
    return (
      <li>
        <span className={styles.letter}>{letter}</span>
        <span>
          <del>{path}</del> <span className="quiet">{`${item.replaced_by} is used instead.`}</span>
        </span>
      </li>
    );
  }
  return (
    <li>
      <span className={styles.letter} aria-hidden="true">
        {letter}
      </span>
      <div>
        <TextButton className={material.name} aria-expanded={open} aria-label={`${letter}, ${path}`} onClick={() => setOpen(!open)}>
          {path}
        </TextButton>
        {partly && <strong className={styles.partly}>{covered.words ? `Read: ${covered.words}` : covered.by_program ? "Only a program went through it" : "Nobody read it"}</strong>}
        {open && (
          <Opened file={item} use={use}>
            {canChange && <UseBlank name={`${letter}, ${path}`} handed={{ file: item, project: isProgram(item) }} use={use} origin={origin} onChoose={(next) => set({ use: next })} />}
            {(covered.words || covered.by_program) && (
              <p>{[covered.words && `Shown to the model: ${covered.words}.`, covered.by_program && "Opened by a program."].filter(Boolean).join(" ")}</p>
            )}
            {item.receipt.secrets.length > 0 && !item.show_secrets && (
              <p>
                <Troubles of={troublesOf({ ...item, receipt: { ...item.receipt, missing: [] }, readable: true })} />
              </p>
            )}
            {item.rules.length > 0 && (
              <ol className={styles.rules} aria-label="Its rules">
                {item.rules.map((rule) => (
                  <li key={rule.quote}>
                    {rule.text} {rule.place && <span className="quiet">{rule.place}</span>}
                  </li>
                ))}
              </ol>
            )}
            {canChange && use === "look" && (
              <Tick label="Its facts may be used too" checked={item.quotable} onChange={(event) => set({ quotable: event.target.checked })} />
            )}
            {canChange && item.receipt.secrets.length > 0 && (
              <Tick label="Show these values to the models" checked={item.show_secrets} onChange={(event) => set({ show_secrets: event.target.checked })} />
            )}
            {mayAct && (
              <AddFiles
                hand={handTo(toldAt(job.id))}
                words="Use another file instead"
                folders={false}
                more={{ replaces: letter }}
                onAdded={() => openPanel("instruct")}
              />
            )}
            <a href={fileUrl(item.id)}>Download</a>
            {canChange && (
              <TextButton disabled={change.isPending} onClick={() => set({ removed: true })}>
                Remove
              </TextButton>
            )}
          </Opened>
        )}
        {change.error && <Problem error={change.error} />}
      </div>
    </li>
  );
}

/** The ways of working that this job was told. What a result should be like stands among the lines. */
export function WaysOfWorking() {
  const { job, mayAct, ended } = useProof();
  const drop = useNotHere(job.id);
  if (job.kept_used.length === 0) return null;
  return (
    <section className={styles.part} aria-label="Ways of working">
      <h3>Ways of working</h3>
      <ul className={styles.ways}>
        {job.kept_used.map(({ id, text }) => (
          <li key={id}>
            {text}{" "}
            {mayAct && !ended && (
              <TextButton disabled={drop.isPending} aria-label={`Not here: ${text}`} onClick={() => drop.mutate(id)}>
                Not here
              </TextButton>
            )}
          </li>
        ))}
      </ul>
      {drop.error && <Problem error={drop.error} />}
    </section>
  );
}
