import type { Person } from "@/api/contract";
import { useSignOut } from "@/api/session";
import { TextButton } from "@/components/Button";
import { Choices, Tick } from "@/components/Field";
import { Popover } from "@/components/Popover";
import { Problem } from "@/components/Said";
import { setNewJobKey, useNewJobKeyChoice } from "./shortcut";
import type { Theme } from "./theme";
import { setTheme, useTheme } from "./theme";

const themes: readonly { value: Theme; label: string }[] = [
  { value: "system", label: "Same as this computer" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

/** Who is signed in, and how the pages look to them. */
export function PersonMenu({ person, inline = false }: { person: Person | null; inline?: boolean }) {
  const settings = (
    <>
      <Appearance />
      {person?.role !== "viewer" && (
        <span className="wide-only">
          <NewJobKey />
        </span>
      )}
      {person?.has_passcode && <SignOut />}
    </>
  );
  if (inline) return settings;
  return (
    <Popover trigger={<TextButton>{person?.name ?? "Appearance"}</TextButton>} title={person?.name ?? "Appearance"} align="end">
      {settings}
    </Popover>
  );
}

function Appearance() {
  return <Choices legend="Appearance" value={useTheme()} options={themes} onChange={setTheme} />;
}

function NewJobKey() {
  return <Tick label="The N key starts a new job" checked={useNewJobKeyChoice()} onChange={(event) => setNewJobKey(event.target.checked)} />;
}

function SignOut() {
  const signOut = useSignOut();
  return (
    <div>
      <TextButton onClick={() => signOut.mutate()}>Sign out</TextButton>
      {signOut.error && <Problem error={signOut.error} />}
    </div>
  );
}
