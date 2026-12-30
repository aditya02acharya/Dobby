import { Link } from "@tanstack/react-router";
import type { Memory } from "@/api/contract";
import { useTrialMemory } from "@/api/learning";
import { Button } from "@/components/Button";
import { Problem } from "@/components/Said";
import { When } from "@/components/When";
import learning from "../Learning.module.css";
import { useDecide, Verbs } from "../memory/Verbs";
import { appliesWords, usesWords } from "../memory/words";
import { useRights } from "../rights";
import styles from "./Lessons.module.css";
import { TrialResult } from "./TrialResult";
import { worthTrying } from "./trial";

export function Lesson({ lesson }: { lesson: Memory }) {
  const { takesPart, decides } = useRights();
  const { decide, isPending, error } = useDecide(lesson);
  const attempt = useTrialMemory();
  const { status, origin, trial } = lesson;
  const unsettled = origin === "job" && status === "candidate";
  return (
    <li className={styles.lesson}>
      <div>
        <h3 className={unsettled ? "pencil" : undefined}>{lesson.text}</h3>
        <p>
          {appliesWords(lesson)} {status !== "candidate" && usesWords(lesson)}
        </p>
        <Origin lesson={lesson} />
        <Verbs memory={lesson} mayChange={decides} />
      </div>
      <div className={styles.beside}>
        {trial ? <TrialResult trial={trial} /> : <p className="quiet">It has not been tried.</p>}
        <div className={learning.acts}>
          {decides && status !== "active" && (
            <Verb label={status === "retired" ? "Use it again" : "Use it from now on"} lesson={lesson} busy={isPending} onClick={() => decide("active")} />
          )}
          {decides && status !== "retired" && (
            <Verb label={status === "active" ? "Stop using it" : "Leave it out"} lesson={lesson} busy={isPending} onClick={() => decide("retired")} />
          )}
          {takesPart && status !== "retired" && worthTrying(trial) && (
            <Verb label={trial ? "Try it again" : "Try it"} lesson={lesson} busy={attempt.isPending} onClick={() => attempt.mutate(lesson.id)} />
          )}
        </div>
        {error && <Problem error={error} />}
        {attempt.error && <Problem error={attempt.error} />}
      </div>
    </li>
  );
}

/** The page has the same verbs for every lesson, so each says aloud which one it is about. */
function Verb({ label, lesson, busy, onClick }: { label: string; lesson: Memory; busy: boolean; onClick: () => void }) {
  return (
    <Button size="lesser" busy={busy} aria-label={`${label}: ${lesson.text}`} onClick={onClick}>
      {label}
    </Button>
  );
}

/** What it rests on. A lesson of Dobby's cites the record of a job, word for word. */
function Origin({ lesson }: { lesson: Memory }) {
  if (lesson.origin !== "job") {
    return (
      <p className="quiet small">
        Written by a person, <When at={lesson.created_at} />.
      </p>
    );
  }
  return (
    <div className={styles.origin}>
      {lesson.evidence && <blockquote>“{lesson.evidence}”</blockquote>}
      <p className="quiet small">
        {lesson.evidence ? "From the record of a job" : "Drawn from a job"}, <When at={lesson.created_at} />.{" "}
        {lesson.job_id && (
          <Link to="/jobs/$id" params={{ id: lesson.job_id }}>
            See the job
          </Link>
        )}
      </p>
    </div>
  );
}
