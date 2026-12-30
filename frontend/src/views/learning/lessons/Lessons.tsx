import type { ReactNode } from "react";
import { useState } from "react";
import type { Memory } from "@/api/contract";
import { useMemory } from "@/api/learning";
import { Button } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import styles from "../Learning.module.css";
import { MemoryForm } from "../memory/MemoryForm";
import { useRights } from "../rights";
import { Lesson } from "./Lesson";
import { TasksKey } from "./TrialResult";

export function Lessons() {
  const memory = useMemory();
  const { takesPart, decides } = useRights();
  const [adding, setAdding] = useState(false);
  return (
    <>
      <div className={styles.opening}>
        <p className={styles.lead}>
          Advice for everybody’s jobs. Dobby draws it from finished jobs, and uses none of it until {decides ? "you put it in use" : "an owner or an approver puts it in use"}. In a
          trial, a model does the same small tasks with and without it.
        </p>
        {takesPart && <Button onClick={() => setAdding(true)}>Write a lesson</Button>}
      </div>
      <Loaded query={memory} reading="Reading the lessons">
        {(all) => {
          const lessons = all.filter((each) => each.kind === "method");
          const those = (status: Memory["status"]) => lessons.filter((each) => each.status === status);
          return (
            <>
              <Listed title="Waiting for a decision" lessons={those("candidate")} none="No lesson is waiting." aside={<TasksKey />} />
              <Listed title="In use" lessons={those("active")} none="Dobby uses no lessons yet." />
              {those("retired").length > 0 && <Listed title="Left out" lessons={those("retired")} />}
            </>
          );
        }}
      </Loaded>
      <Dialog open={adding} onClose={() => setAdding(false)} title="Write a lesson">
        {!decides && <p>It waits until an owner or an approver puts it in use.</p>}
        <MemoryForm kind="method" onDone={() => setAdding(false)} />
      </Dialog>
    </>
  );
}

function Listed({ title, lessons, none, aside }: { title: string; lessons: readonly Memory[]; none?: string; aside?: ReactNode }) {
  return (
    <Section title={title} className={styles.kept} aside={lessons.length > 0 && aside}>
      {lessons.length === 0 && <p className={styles.none}>{none}</p>}
      <ul>
        {lessons.map((each) => (
          <Lesson key={each.id} lesson={each} />
        ))}
      </ul>
    </Section>
  );
}
