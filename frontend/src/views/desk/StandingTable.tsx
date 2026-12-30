import { Link } from "@tanstack/react-router";
import type { Person, StandingWork } from "@/api/contract";
import { usePeople } from "@/api/setup";
import { When } from "@/components/When";
import { triggerWords } from "@/lib/schedule";
import { endWords, tellsWords } from "@/lib/standing";
import styles from "./DeskView.module.css";

/** On a phone each row becomes a short list, with the column's name before each value. */
export function StandingTable({ work, me }: { work: readonly StandingWork[]; me: Person | null }) {
  const people = usePeople().data ?? [];
  return (
    <table className={styles.table}>
      <thead>
        <tr>
          <th scope="col">Job</th>
          <th scope="col">Runs</th>
          <th scope="col">Tells</th>
          <th scope="col">Last run</th>
          <th scope="col">Ends</th>
        </tr>
      </thead>
      <tbody>
        {work.map((each) => (
          <tr key={each.id}>
            <th scope="row">
              <Link to="/standing" search={{ work: each.id }}>
                {each.title}
              </Link>
            </th>
            <td data-label="Runs">{each.active ? triggerWords(each.trigger) : `Off. ${each.end_reason}`}</td>
            <td data-label="Tells">{tellsWords(each, people, me)}</td>
            <td data-label="Last run">
              {each.last_run_at ? (
                <span>
                  <When at={each.last_run_at} />
                  {each.last_change && `: ${each.last_change}`}
                </span>
              ) : (
                "Not yet"
              )}
            </td>
            <td data-label="Ends">{endWords(each)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
