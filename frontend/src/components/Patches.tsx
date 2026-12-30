import type { CheckStatus } from "@/api/contract";
import { checkWord } from "@/lib/checks";
import styles from "./Patches.module.css";

/** One check. Say its status in words beside it: the patch itself is hidden from screen readers. */
export function Patch({ status }: { status: CheckStatus }) {
  return <i className={styles.patch} data-status={status} aria-hidden="true" />;
}

/** A patch with its status in words for those who cannot see it, for lists of checks. */
export function PatchFor({ status }: { status: CheckStatus }) {
  return (
    <span className={styles.lone}>
      <Patch status={status} />
      <span className="visually-hidden">{`${checkWord(status)}: `}</span>
    </span>
  );
}
