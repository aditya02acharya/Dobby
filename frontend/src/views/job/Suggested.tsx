import { Link } from "@tanstack/react-router";
import { useState } from "react";
import type { Suggestion } from "@/api/contract";
import { useAnswerSuggestion } from "@/api/learning";
import { Button } from "@/components/Button";
import { Problem } from "@/components/Said";
import styles from "./Suggested.module.css";
import { useProof } from "./proof";

/** The one thing that Dobby would keep from this job, once, for the person who asked for it. Below the work, which comes first. */
export function Suggested() {
  const { job, ended } = useProof();
  const answer = useAnswerSuggestion(job.id);
  const [kept, setKept] = useState(false);
  if (kept) {
    return (
      <p role="status" className={styles.suggested}>
        Kept for later jobs.{" "}
        <Link to="/setup" search={{ part: "kept" }}>
          See what is kept
        </Link>
      </p>
    );
  }
  const { suggestion } = job;
  if (!suggestion || !ended) return null;
  const say = (keep: boolean) => answer.mutate({ keep }, { onSuccess: () => setKept(keep) });
  return (
    <section className={styles.suggested} aria-label="A suggestion for later jobs">
      <p>{`Dobby suggests keeping this for later jobs: “${suggestion.text}”`}</p>
      <Because suggestion={suggestion} />
      <div className={styles.answers}>
        <Button size="lesser" busy={answer.isPending} onClick={() => say(true)}>
          Keep it
        </Button>
        <Button size="lesser" busy={answer.isPending} onClick={() => say(false)}>
          No
        </Button>
      </div>
      {answer.error && <Problem error={answer.error} />}
    </section>
  );
}

function Because({ suggestion: { words, earlier_job_id: earlier, earlier_title: title } }: { suggestion: Suggestion }) {
  return (
    <p className="quiet small">
      {earlier && title ? (
        <>
          The same came up in{" "}
          <Link to="/jobs/$id" params={{ id: earlier }}>
            {title}
          </Link>
          . Here:{" "}
        </>
      ) : (
        "Because of "
      )}
      <q>{words}</q>
    </p>
  );
}
