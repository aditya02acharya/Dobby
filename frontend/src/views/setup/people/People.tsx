import { useState } from "react";
import type { Person } from "@/api/contract";
import { useSession } from "@/api/session";
import { useDeletePerson, usePeople } from "@/api/setup";
import { Button, TextButton } from "@/components/Button";
import { Confirm, Dialog } from "@/components/Dialog";
import { SelectField } from "@/components/Field";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { roleWords } from "@/lib/words";
import { OwnersOnly, useIsOwner } from "../OwnersOnly";
import styles from "../Setup.module.css";
import { PersonForm } from "./PersonForm";

export function People() {
  const people = usePeople();
  const owner = useIsOwner();
  const [adding, setAdding] = useState(false);
  return (
    <OwnersOnly>
      <Loaded query={people} reading="Reading who uses Dobby">
        {(all) => (
          <>
            {!all.some((each) => each.has_passcode) && <p className={styles.lead}>{openWords(all)}</p>}
            <Section
              title="People"
              aside={
                owner && (
                  <Button size="lesser" onClick={() => setAdding(true)}>
                    Add a person
                  </Button>
                )
              }
            >
              <table className={styles.people}>
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Role</th>
                    <th scope="col">
                      <span className="visually-hidden">Change</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {all.map((person) => (
                    <Row key={person.id} person={person} all={all} />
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

/** Without any passcode, nothing stands between Dobby and whoever finds its address. */
function openWords(people: readonly Person[]): string {
  const alone = people.length === 1 ? ` as ${people[0]!.name}` : "";
  return `Nobody has a passcode, so anyone who can open this address uses Dobby${alone}. Give an owner a passcode before other computers can reach it.`;
}

const NOBODY = "";

function Row({ person, all }: { person: Person; all: readonly Person[] }) {
  const mine = useSession().data?.person?.id;
  const me = mine === person.id;
  const owner = useIsOwner();
  const remove = useDeletePerson();
  // Whoever can only read jobs cannot take one over.
  const heirs = all.filter((each) => each.id !== person.id && each.role !== "viewer");
  const [successor, setSuccessor] = useState(heirs.find((each) => each.id === mine)?.id ?? NOBODY);
  const [open, setOpen] = useState<"change" | "remove" | null>(null);
  const close = () => setOpen(null);
  return (
    <tr>
      <th scope="row">
        {person.name}
        {me && " (you)"}
        {!person.has_passcode && all.some((each) => each.has_passcode) && <span>Has no passcode, and cannot sign in</span>}
      </th>
      <td data-label="Role">{roleWords[person.role]}</td>
      <td>
        {owner && (
          <div className={styles.verbs}>
            <Button size="lesser" aria-label={`Change ${person.name}`} onClick={() => setOpen("change")}>
              Change
            </Button>
            <TextButton aria-label={`Remove ${person.name}`} onClick={() => setOpen("remove")}>
              Remove
            </TextButton>
          </div>
        )}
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
          onConfirm={() => remove.mutate({ id: person.id, successor: successor === NOBODY ? undefined : successor }, { onSuccess: close })}
        >
          <p>They can no longer sign in. Where they approved something that has not happened yet, Dobby asks again. Their finished jobs stay.</p>
          {heirs.length > 0 && (
            <SelectField
              label="Who takes over their unfinished jobs and standing work?"
              value={successor}
              onChange={setSuccessor}
              options={[
                ...heirs.map((each) => ({ value: each.id, label: each.id === mine ? `${each.name} (you)` : each.name })),
                { value: NOBODY, label: "Nobody. The jobs stop and the standing work is paused" },
              ]}
            />
          )}
        </Confirm>
      </td>
    </tr>
  );
}
