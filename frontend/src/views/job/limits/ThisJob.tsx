import { useState } from "react";
import type { JobPeople, Person } from "@/api/contract";
import { useShareJob } from "@/api/jobs";
import { useSession } from "@/api/session";
import { usePeople } from "@/api/setup";
import { PeopleBlank } from "@/components/PeopleBlank";
import { Problem } from "@/components/Said";
import { DeleteJob } from "./DeleteJob";
import { useProof } from "../proof";
import styles from "./Limits.module.css";

/** Who else has to do with this job, and the way to be rid of it. */
export function ThisJob() {
  const { job, mayAct } = useProof();
  const people = usePeople().data;
  const me = useSession().data?.person ?? null;
  // Owners see and approve every job, and whoever asked for it sees it anyway.
  const others = people?.filter((each) => each.role !== "owner" && each.name !== job.requested_by);
  return (
    <section aria-label="This job">
      <h3>This job</h3>
      {mayAct && others && others.length > 0 ? <Shared people={others} me={me} /> : <SharedNames />}
      <p className="quiet">Owners see every job.</p>
      {mayAct && <DeleteJob />}
    </section>
  );
}

function SharedNames() {
  const { viewers, approvers } = useProof().job;
  return (
    <dl className={styles.split}>
      <div>
        <dt>Shared with</dt>
        <dd>{viewers.length > 0 ? viewers.join(", ") : "Nobody"}</dd>
      </div>
      {approvers.length > 0 && (
        <div>
          <dt>May also approve</dt>
          <dd>{approvers.join(", ")}</dd>
        </div>
      )}
    </dl>
  );
}

function Shared({ people, me }: { people: readonly Person[]; me: Person | null }) {
  const { job } = useProof();
  const share = useShareJob(job.id);
  const deciders = people.filter((each) => each.role === "approver");
  // What was ticked holds from that moment, so that a second tick adds to the first.
  const [ticked, setTicked] = useState<JobPeople | null>(null);
  const now = ticked ?? { viewers: idsOf(job.viewers, people), approvers: idsOf(job.approvers, people) };
  const change = (next: Partial<JobPeople>) => {
    const wanted = { ...now, ...next };
    setTicked(wanted);
    share.mutate(wanted, { onSettled: () => setTicked(null) });
  };
  return (
    <>
      <dl className={styles.split}>
        <div>
          <dt>Shared with</dt>
          <dd>
            <PeopleBlank label="Who else may see this job?" people={people} me={me} value={now.viewers} nobody="nobody" onChange={(viewers) => change({ viewers })} />
          </dd>
        </div>
        {deciders.length > 0 && (
          <div>
            <dt>May also approve</dt>
            <dd>
              <PeopleBlank label="Who else may approve?" people={deciders} me={me} value={now.approvers} nobody="nobody" onChange={(approvers) => change({ approvers })} />
            </dd>
          </div>
        )}
      </dl>
      {share.error && <Problem error={share.error} />}
    </>
  );
}

/** A job names its people, and no two people share a name. */
const idsOf = (names: readonly string[], people: readonly Person[]): string[] =>
  people.filter((each) => names.includes(each.name)).map((each) => each.id);
