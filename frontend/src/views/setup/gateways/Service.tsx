import { useEffect, useRef, useState } from "react";
import { TextButton } from "@/components/Button";
import styles from "./Provider.module.css";
import { PasteField } from "./PasteField";
import { ServiceChoice } from "./ServiceChoice";
import type { Provider } from "./useProvider";

/** Whose key or address it is: said by its form, or chosen by the person. */
export function Service({ provider }: { provider: Provider }) {
  const { heard, preset, presets } = provider;
  const [listed, setListed] = useState(false);
  // A secret that can only be one kind of sign-in leaves only the services that take it.
  const way = heard?.given.includes("client_secret") || heard?.given.includes("certificate") ? "entra" : null;
  const words = useRef<HTMLDivElement>(null);
  // The field that had the focus is gone once something was pasted into it.
  useEffect(() => {
    if (heard) words.current?.focus();
  }, [heard]);

  if (!heard && !preset && !listed) return <PasteField provider={provider} onList={() => setListed(true)} />;
  return (
    <div className={styles.service}>
      {heard && (
        <div ref={words} tabIndex={-1} className={styles.heard} role="status">
          <p>
            <strong>{heard.message}</strong> {heard.ending}
          </p>
          {heard.warning && <p className={styles.warning}>{heard.warning}</p>}
        </div>
      )}
      {(listed || !preset) && (
        <ServiceChoice
          presets={presets}
          method={way}
          value={preset?.key ?? null}
          onChange={(key) => {
            setListed(true); // it stays, so that the page says which one was chosen
            provider.choose(key);
          }}
        />
      )}
      {preset && (
        <div className={styles.about}>
          {!listed && !heard && <p><strong>{preset.name}</strong></p>}
          {preset.note && !(heard && preset.key === "custom") && <p className="small">{preset.note}</p>}
          {preset.warning && <p className={`small ${styles.warning}`}>{preset.warning}</p>}
        </div>
      )}
      <p className={styles.others}>
        {preset && !listed && <TextButton onClick={() => setListed(true)}>{heard ? "It is for another service" : "Choose another service"}</TextButton>}
        {!provider.stored && (
          <TextButton
            onClick={() => {
              setListed(false);
              provider.startAgain();
            }}
          >
            {heard ? "Paste something else" : "Paste a key or an address instead"}
          </TextButton>
        )}
      </p>
    </div>
  );
}
