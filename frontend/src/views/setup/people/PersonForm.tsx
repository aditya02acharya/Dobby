import { useState } from "react";
import type { Person, Role } from "@/api/contract";
import { useSavePerson } from "@/api/setup";
import { Button } from "@/components/Button";
import { Choices, TextField } from "@/components/Field";
import { Problem } from "@/components/Said";
import { roleWords } from "@/lib/words";
import styles from "../Setup.module.css";

const may: Record<Role, string> = {
  owner: "Changes this setup, and decides on anything that any job asks.",
  approver: "Starts jobs, and decides on actions in their own jobs and where they are named.",
  member: "Starts jobs. An approver or an owner decides on what leaves.",
  viewer: "Reads jobs and their results. Changes nothing.",
};

export function PersonForm({ person, onDone }: { person?: Person; onDone: () => void }) {
  const save = useSavePerson();
  const [name, setName] = useState(person?.name ?? "");
  const [role, setRole] = useState<Role>(person?.role ?? "member");
  const [passcode, setPasscode] = useState("");
  const [tried, setTried] = useState(false);
  const problems = {
    name: name.trim() === "" ? "Write a name." : null,
    passcode: passcode !== "" && passcode.length < 8 ? "Use at least 8 characters." : null,
  };
  return (
    <form
      className={styles.form}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        setTried(true);
        if (save.isPending || problems.name || problems.passcode) return;
        save.mutate(
          { ...(person && { id: person.id }), person: { name: name.trim(), role, passcode: passcode === "" ? null : passcode } },
          { onSuccess: onDone },
        );
      }}
    >
      <TextField label="Name" value={name} maxLength={100} onChange={(event) => setName(event.target.value)} problem={tried ? problems.name : null} />
      <Choices
        legend="Role"
        value={role}
        onChange={setRole}
        options={(Object.keys(may) as Role[]).map((value) => ({ value, label: roleWords[value], hint: may[value] }))}
      />
      {person && person.role !== "viewer" && role === "viewer" && (
        <p role="status">Saving this stops their unfinished jobs and pauses their standing work.</p>
      )}
      <TextField
        label="Passcode"
        type="password"
        autoComplete="new-password"
        value={passcode}
        onChange={(event) => setPasscode(event.target.value)}
        problem={tried ? problems.passcode : null}
        hint={person?.has_passcode ? "Leave this empty to keep the one they have." : "At least 8 characters. As soon as one person has one, everybody has to sign in."}
      />
      {save.error && <Problem error={save.error} />}
      <Button type="submit" look="ink" busy={save.isPending}>
        {person ? "Save" : "Add this person"}
      </Button>
    </form>
  );
}
