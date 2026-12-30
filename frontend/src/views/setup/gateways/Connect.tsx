import type { ReactNode } from "react";
import { Button } from "@/components/Button";
import { Problem } from "@/components/Said";
import { More, Place, YourData } from "./Details";
import { journeyOf } from "./draft";
import styles from "./Provider.module.css";
import { SignIn } from "./SignIn";
import type { Provider } from "./useProvider";

/** What is still missing, where it will go, and the button that sends it. */
export function Connect({ provider }: { provider: Provider }) {
  const { preset, draft, stored, failure } = provider;
  if (!preset) return null;
  const verb = !stored ? `Connect to ${preset.key === "custom" ? "it" : preset.name} and test it` : "Save and test it";
  return (
    <>
      <Place provider={provider} />
      {!preset.on_own_machine && <SignIn provider={provider} />}
      <YourData provider={provider} />
      <More provider={provider} />
      {failure && <Problem error={new Error(failure)} />}
      <div className={styles.send}>
        <Button type="submit" look="ink" busy={provider.testing}>
          {provider.testing ? "Testing it. This can take a minute" : verb}
        </Button>
        <p className="quiet small">{journeyOf(draft, preset)}</p>
      </div>
    </>
  );
}

export function ProviderForm({ provider, className, children }: { provider: Provider; className?: string | undefined; children: ReactNode }) {
  return (
    <form
      className={[styles.form, className].filter(Boolean).join(" ")}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        provider.submit();
      }}
    >
      {children}
    </form>
  );
}
