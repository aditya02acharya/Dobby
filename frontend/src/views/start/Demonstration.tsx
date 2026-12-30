import type { Gateway, GatewayPreset } from "@/api/contract";
import { Button } from "@/components/Button";
import { Copyable } from "@/components/Copyable";
import { Problem } from "@/components/Said";
import styles from "./StartView.module.css";
import { useDemonstration } from "./useDemonstration";

/** To look round without a key. It must never be mistaken for the real thing. */
export function Demonstration({ preset, stored }: { preset: GatewayPreset | undefined; stored: Gateway | undefined }) {
  const demo = useDemonstration();
  if (!preset) return null;
  return (
    <aside className={styles.demo} aria-label="Demonstration">
      <h2>No key at hand?</h2>
      <p>
        You can look round with a demonstration. <strong>No model runs in it.</strong> Its answers were written in advance and are not
        real, and every page says so while it is on.
      </p>
      <Button busy={demo.isPending} onClick={() => demo.mutate({ preset, id: stored?.id })}>
        {demo.isPending ? "Starting the demonstration" : "Try the demonstration"}
      </Button>
      {demo.error && (
        <>
          <Problem error={demo.error} />
          <Copyable label="It has to be started with Dobby" text="docker compose --profile demo up -d" />
        </>
      )}
    </aside>
  );
}
