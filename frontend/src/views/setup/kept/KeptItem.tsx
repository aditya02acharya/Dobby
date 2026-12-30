import { Link } from "@tanstack/react-router";
import { useState } from "react";
import type { Kept } from "@/api/contract";
import { useForget, useOffer, useShare } from "@/api/learning";
import { Button, TextButton } from "@/components/Button";
import { Confirm, Dialog } from "@/components/Dialog";
import { KeptForm } from "@/components/KeptForm";
import { Problem } from "@/components/Said";
import { useNow } from "@/lib/useNow";
import { useRights } from "../rights";
import styles from "./Kept.module.css";
import { TrialResult } from "./TrialResult";
import { Versions } from "./Versions";
import { forWords, unusedWords } from "./words";

export function KeptItem({ kept }: { kept: Kept }) {
  const { takesPart, owns } = useRights();
  const unused = unusedWords(kept, useNow());
  const mayChange = takesPart && (kept.yours || (kept.everybody && owns));
  return (
    <li>
      <div>
        <h3>{kept.text}</h3>
        <p className={`quiet small ${styles.from}`}>
          {[forWords(kept), unused, !kept.yours && `Written by ${kept.by}.`].filter(Boolean).join(" ")} <Origin kept={kept} />
        </p>
        {mayChange && <Verbs kept={kept} />}
      </div>
      {kept.offered && (
        <div className={styles.beside}>
          <Offered kept={kept} />
        </div>
      )}
    </li>
  );
}

/** What in which job led to it. */
function Origin({ kept }: { kept: Kept }) {
  const { suggested, evidence, job_id: job, job_title: title } = kept;
  if (!job) return null;
  return (
    <>
      {suggested ? "Dobby suggested it after " : "Written beside "}
      <Link to="/jobs/$id" params={{ id: job }}>
        {title}
      </Link>
      {evidence ? (
        <>
          : <q>{evidence}</q>
        </>
      ) : (
        "."
      )}
    </>
  );
}

function Verbs({ kept }: { kept: Kept }) {
  const forget = useForget();
  const offer = useOffer();
  const share = useShare();
  const [open, setOpen] = useState<"change" | "forget" | null>(null);
  const close = () => setOpen(null);
  return (
    <div className={styles.verbs}>
      <TextButton aria-label={`Change: ${kept.text}`} onClick={() => setOpen("change")}>
        Change
      </TextButton>
      {kept.yours && !kept.offered && (
        <TextButton aria-label={`Offer it for everybody: ${kept.text}`} disabled={offer.isPending} onClick={() => offer.mutate({ id: kept.id, offered: true })}>
          Offer it for everybody
        </TextButton>
      )}
      {kept.everybody && (
        <TextButton aria-label={`Only for me: ${kept.text}`} disabled={share.isPending} onClick={() => share.mutate({ id: kept.id, shared: false })}>
          Only for me
        </TextButton>
      )}
      <TextButton aria-label={`Forget: ${kept.text}`} onClick={() => setOpen("forget")}>
        Forget
      </TextButton>
      {(offer.error ?? share.error) && <Problem error={(offer.error ?? share.error)!} />}
      <Dialog open={open === "change"} onClose={close} title="Change it">
        {kept.everybody && <p>If you change the words, it is tried again before everybody’s jobs go by it.</p>}
        <KeptForm kept={kept} onDone={close} />
        {kept.version > 1 && <Versions kept={kept} onDone={close} />}
      </Dialog>
      <Confirm
        open={open === "forget"}
        onClose={close}
        title="Forget this?"
        action="Forget it"
        busy={forget.isPending}
        error={forget.error}
        onConfirm={() => forget.mutate(kept.id, { onSuccess: close })}
      >
        <p>“{kept.text}”</p>
        <p>No later job goes by it. Its earlier wording goes too. In the briefs of past jobs it stays as a line.</p>
      </Confirm>
    </div>
  );
}

/** It was tried first, so that whoever decides can see what came of it. */
function Offered({ kept }: { kept: Kept }) {
  const { owns } = useRights();
  const offer = useOffer();
  const share = useShare();
  const decided = kept.trial?.status === "done";
  return (
    <>
      {kept.trial && <TrialResult trial={kept.trial} />}
      {!owns && <p className="small">An owner decides whether everybody’s jobs go by it.</p>}
      <div className={styles.verbs}>
        {owns && decided && (
          <Button size="lesser" busy={share.isPending} aria-label={`Use it for everybody: ${kept.text}`} onClick={() => share.mutate({ id: kept.id, shared: true })}>
            Use it for everybody
          </Button>
        )}
        {kept.trial?.status === "failed" && kept.yours && (
          <Button size="lesser" busy={offer.isPending} aria-label={`Try it again: ${kept.text}`} onClick={() => offer.mutate({ id: kept.id, offered: true })}>
            Try it again
          </Button>
        )}
        <Button size="lesser" busy={offer.isPending} aria-label={`${kept.yours ? "Only for me" : "No"}: ${kept.text}`} onClick={() => offer.mutate({ id: kept.id, offered: false })}>
          {kept.yours ? "Only for me" : "No"}
        </Button>
      </div>
      {(offer.error ?? share.error) && <Problem error={(offer.error ?? share.error)!} />}
    </>
  );
}
