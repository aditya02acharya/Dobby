import type { Person } from "@/api/contract";
import { list, roleWords } from "@/lib/words";
import { BlankButton } from "./BlankButton";
import { Tick } from "./Field";
import { Popover } from "./Popover";

export interface PeopleBlankProps {
  /** Asks the question, and names the list: "Who else may see this job?" */
  label: string;
  people: readonly Person[];
  /** Ids. Somebody who has left stays in the list until taken out. */
  value: readonly string[];
  onChange: (ids: string[]) => void;
  /** What the blank says when nobody is chosen: "nobody else". */
  nobody: string;
  /** Says "me" in place of this person's name, because a blank is written in the person's voice. */
  me?: Person | null;
}

/** A blank in a sentence that holds people. */
export function PeopleBlank({ label, people, value, onChange, nobody, me }: PeopleBlankProps) {
  const nameOf = (id: string) => (id === me?.id ? "me" : (people.find((each) => each.id === id)?.name ?? "someone who has left"));
  const words = value.length > 0 ? list(value.map(nameOf)) : nobody;
  const gone = value.filter((id) => !people.some((each) => each.id === id));
  const toggle = (id: string, chosen: boolean) => onChange(chosen ? [...value, id] : value.filter((each) => each !== id));
  return (
    <Popover
      title={label}
      trigger={
        <BlankButton set={value.length > 0} aria-label={`${label} ${words}`}>
          {words}
        </BlankButton>
      }
    >
      <div role="group" aria-label={label}>
        {people.map((each) => (
          <Tick
            key={each.id}
            label={each.id === me?.id ? `${each.name} (you)` : each.name}
            hint={roleWords[each.role]}
            checked={value.includes(each.id)}
            onChange={(event) => toggle(each.id, event.target.checked)}
          />
        ))}
        {gone.map((id) => (
          <Tick key={id} label="Someone who has left" checked onChange={() => toggle(id, false)} />
        ))}
      </div>
    </Popover>
  );
}
