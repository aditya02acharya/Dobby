import type { Person } from "@/api/contract";
import { useSignOut } from "@/api/session";
import { TextButton } from "@/components/Button";
import { Choices } from "@/components/Field";
import { Popover } from "@/components/Popover";
import { Problem } from "@/components/Said";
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

function SignOut() {
  const signOut = useSignOut();
  return (
    <div>
      <TextButton onClick={() => signOut.mutate()}>Sign out</TextButton>
      {signOut.error && <Problem error={signOut.error} />}
    </div>
  );
}
