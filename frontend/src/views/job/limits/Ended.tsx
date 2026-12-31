import type { JobDetail } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Popover } from "@/components/Popover";
import { When } from "@/components/When";
import { formatMoney } from "@/lib/money";
import { HowItWent } from "../JobHead";
import { useProof } from "../proof";
import styles from "./Limits.module.css";

const endWords: Partial<Record<JobDetail["status"], string>> = { cancelled: "Ended", blocked: "Ended" };

/** When it ended, what it cost, and the way to how it went. */
export function Ended() {
  const { job } = useProof();
  return (
    <p className={styles.ended}>
      <span>
        {endWords[job.status] ?? "Finished"} {job.finished_at && <When at={job.finished_at} as="afterVerb" />}
        {` for ${formatMoney(job.spend.spent_usd)}.`}
      </span>
      <HowItWent />
      <NotTried />
    </p>
  );
}

/** What nobody tried with any result of this kind. Whoever has read it once knows it. */
function NotTried() {
  const usual = useProof().job.outcome?.usual ?? [];
  if (usual.length === 0) return null;
  return (
    <Popover trigger={<TextButton>Not tried</TextButton>} title="What nobody tried">
      <ul className={styles.usual}>
        {usual.map((each) => (
          <li key={each}>{each}</li>
        ))}
      </ul>
    </Popover>
  );
}
