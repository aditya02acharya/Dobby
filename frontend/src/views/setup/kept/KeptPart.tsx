import { useState } from "react";
import type { Kept } from "@/api/contract";
import { useKept } from "@/api/learning";
import { Button } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { KeptForm } from "@/components/KeptForm";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { useRights } from "../rights";
import styles from "./Kept.module.css";
import { KeptItem } from "./KeptItem";

/** Everything that later jobs go by. What is only suggested waits on its job, and never here. */
export function KeptPart() {
  const kept = useKept();
  const { takesPart } = useRights();
  const [adding, setAdding] = useState(false);
  return (
    <>
      <div className={styles.opening}>
        <p>
          Dobby picks those that fit a job. What you say in the job counts more, and none of them changes a limit, a permission or a check.
        </p>
        {takesPart && <Button onClick={() => setAdding(true)}>Add a sentence</Button>}
      </div>
      <Loaded query={kept} reading="Reading what is kept">
        {(all) =>
          all.length === 0 ? (
            <p>Nothing is kept yet. When you have corrected the same thing twice, write it here.</p>
          ) : (
            <>
              <Group title="Offered for everybody" those={all.filter((each) => !each.yours && !each.everybody)} />
              <Group title="Yours" those={all.filter((each) => each.yours)} />
              <Group title="Everybody’s" those={all.filter((each) => each.everybody)} />
            </>
          )
        }
      </Loaded>
      <Dialog open={adding} onClose={() => setAdding(false)} title="Keep a sentence for later jobs">
        <KeptForm onDone={() => setAdding(false)} />
      </Dialog>
    </>
  );
}

function Group({ title, those }: { title: string; those: readonly Kept[] }) {
  if (those.length === 0) return null;
  return (
    <Section title={title} className={styles.group}>
      <ul className={styles.kept}>
        {those.map((each) => (
          <KeptItem key={each.id} kept={each} />
        ))}
      </ul>
    </Section>
  );
}
