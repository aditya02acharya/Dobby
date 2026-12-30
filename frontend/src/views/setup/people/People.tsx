import { useState } from "react";
import type { Person } from "@/api/contract";
import { useSession } from "@/api/session";
import { useDeletePerson, usePeople } from "@/api/setup";
import { Button, TextButton } from "@/components/Button";
import { Confirm, Dialog } from "@/components/Dialog";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { day } from "@/lib/time";
import { roleWords } from "@/lib/words";
import { OwnersOnly } from "../OwnersOnly";
import styles from "../Setup.module.css";
import { PersonForm } from "./PersonForm";

export function People() {
  const people = usePeople();
  const [adding, setAdding] = useState(false);
  return (
    <OwnersOnly>
      <Loaded query={people} reading="Reading who uses Dobby">
        {(all) => (
          <>
            <p className={styles.lead}>{signInWords(all)}</p>
            <Section title="People" aside={<Button size="lesser" onClick={() => setAdding(true)}>Add a person</Button>}>
              <table className={styles.people}>
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Role</th>
                    <th scope="col">Passcode</th>
                    <th scope="col">
                      <span className="visually-hidden">Change</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {all.map((person) => (
                    <Row key={person.id} person={person} />
                  ))}
                </tbody>
              </table>
            </Section>
          </>
        )}
      </Loaded>
      <Dialog open={adding} onClose={() => setAdding(false)} title="Add a person">
        <PersonForm onDone={() => setAdding(false)} />
      </Dialog>
    </OwnersOnly>
  );
}

/** What stands between Dobby and whoever finds its address. */
function signInWords(people: readonly Person[]): string {
  if (people.some((each) => each.has_passcode)) return "Everybody signs in with a name and a passcode.";
  const alone = people.length === 1 ? ` as ${people[0]!.name}` : "";
  return `Nobody has a passcode, so anyone who can open this address uses Dobby${alone}. Give an owner a passcode before other computers can reach it.`;
}

function Row({ person }: { person: Person }) {
  const me = useSession().data?.person?.id === person.id;
  const remove = useDeletePerson();
  const [open, setOpen] = useState<"change" | "remove" | null>(null);
  const close = () => setOpen(null);
  return (
    <tr>
      <th scope="row">
        {person.name}
        {me && " (you)"}
        <span>
          since <time dateTime={person.created_at}>{day(person.created_at)}</time>
        </span>
      </th>
      <td data-label="Role">{roleWords[person.role]}</td>
      <td data-label="Passcode">{person.has_passcode ? "Set" : "None"}</td>
      <td>
        <div className={styles.verbs}>
          <Button size="lesser" aria-label={`Change ${person.name}`} onClick={() => setOpen("change")}>
            Change
          </Button>
          <TextButton aria-label={`Remove ${person.name}`} onClick={() => setOpen("remove")}>
            Remove
          </TextButton>
        </div>
        <Dialog open={open === "change"} onClose={close} title={`Change ${person.name}`}>
          <PersonForm person={person} onDone={close} />
        </Dialog>
        <Confirm
          open={open === "remove"}
          onClose={close}
          title={`Remove ${person.name}?`}
          action="Remove this person"
          keep="Keep them"
          busy={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(person.id, { onSuccess: close })}
        >
          <p>They can no longer sign in. Where they approved something that has not happened yet, Dobby asks again. Their jobs stay.</p>
        </Confirm>
      </td>
    </tr>
  );
}
