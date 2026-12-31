import { Link } from "@tanstack/react-router";
import type { Action } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Popover } from "@/components/Popover";
import { numberWord, phrase } from "@/lib/words";
import styles from "./JobHead.module.css";
import { useProof } from "./proof";

/** What has left Dobby and cannot be taken back, with the way to each of them. */
export function Sent({ actions }: { actions: readonly Action[] }) {
  const { job } = useProof();
  const to = (action: Action) => ({ to: "/jobs/$id/approve/$actionId", params: { id: job.id, actionId: action.id } }) as const;
  return (
    <>
      {sentWords(actions)}{" "}
      {actions.length === 1 ? (
        <Link {...to(actions[0]!)}>Open</Link>
      ) : (
        <Popover trigger={<TextButton>Open</TextButton>} title="What was done outside Dobby">
          <ul className={styles.sent}>
            {actions.map((action) => (
              <li key={action.id}>
                <Link {...to(action)}>{action.title}</Link>
              </li>
            ))}
          </ul>
        </Popover>
      )}
    </>
  );
}

/** "Sent to two people." What is not a message is named by its title. */
export function sentWords(actions: readonly Pick<Action, "verb" | "title" | "destination">[]): string {
  if (actions.some(({ verb }) => verb !== "share")) {
    return actions.length === 1 ? `Done: ${phrase(actions[0]!.title)}.` : `${numberWord(actions.length)} things were done outside Dobby.`;
  }
  const people = new Set(actions.flatMap(({ destination }) => destination.split(/[,;]\s*/)));
  return people.size === 1 ? `Sent to ${[...people][0]}.` : `Sent to ${numberWord(people.size).toLowerCase()} people.`;
}
