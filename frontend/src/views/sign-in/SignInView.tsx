import { getRouteApi, useRouter } from "@tanstack/react-router";
import { useState } from "react";
import { useSignIn } from "@/api/session";
import { useTitle } from "@/app/title";
import { Button } from "@/components/Button";
import { TextField } from "@/components/Field";
import { Problem } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import styles from "./SignInView.module.css";

const route = getRouteApi("/sign-in");

export function SignInView() {
  useTitle("Sign in");
  const { next = "/" } = route.useSearch();
  const router = useRouter();
  const signIn = useSignIn();
  const [name, setName] = useState("");
  const [passcode, setPasscode] = useState("");
  return (
    <main className={styles.page}>
      <h1>Sign in to Dobby</h1>
      <Sheet>
        <form
          className={styles.form}
          onSubmit={(event) => {
            event.preventDefault();
            signIn.mutate({ name: name.trim(), passcode }, { onSuccess: () => router.history.push(next) });
          }}
        >
          <TextField label="Name" required autoComplete="username" value={name} onChange={(e) => setName(e.target.value)} />
          <TextField
            label="Passcode"
            type="password"
            required
            autoComplete="current-password"
            value={passcode}
            onChange={(e) => setPasscode(e.target.value)}
          />
          {signIn.error && <Problem error={signIn.error} />}
          <Button type="submit" look="ink" busy={signIn.isPending}>
            Sign in
          </Button>
        </form>
      </Sheet>
      <p className="quiet small">An owner sets names and passcodes under Setup, People.</p>
    </main>
  );
}
