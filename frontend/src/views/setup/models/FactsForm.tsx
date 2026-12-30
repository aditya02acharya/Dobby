import { useState } from "react";
import type { ModelInfo } from "@/api/contract";
import type { useEditModel } from "@/api/setup";
import { Button, TextButton } from "@/components/Button";
import { TextField } from "@/components/Field";
import { Problem } from "@/components/Said";
import { readMoney } from "@/lib/money";
import styles from "./Models.module.css";

export interface FactsFormProps {
  model: ModelInfo;
  edit: ReturnType<typeof useEditModel>;
  onDone: () => void;
  onCancel?: () => void;
}

/** The two halves of a price belong together: with only one, a model would look cheap. */
export function FactsForm({ model, edit, onDone, onCancel }: FactsFormProps) {
  const [incoming, setIncoming] = useState(model.input_usd_per_million ?? "");
  const [outgoing, setOutgoing] = useState(model.output_usd_per_million ?? "");
  const [cached, setCached] = useState(model.cached_usd_per_million ?? "");
  const [context, setContext] = useState(model.context_tokens === null ? "" : String(model.context_tokens));
  const [tried, setTried] = useState(false);

  const size = Number(context.replaceAll(/[,\s]/g, ""));
  const problems = {
    price: readMoney(incoming) === null || readMoney(outgoing) === null ? "Enter both prices, such as 0.60. Write 0 if it costs nothing." : null,
    cached: cached.trim() !== "" && readMoney(cached) === null ? "Write an amount, or leave this empty." : null,
    context: context.trim() !== "" && !(Number.isInteger(size) && size >= 1_000) ? "Write a number of tokens, such as 32,768." : null,
  };
  const save = (change: Parameters<typeof edit.mutate>[0]["edit"]) => edit.mutate({ ref: model.ref, edit: change }, { onSuccess: onDone });

  return (
    <form
      className={styles.facts}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        setTried(true);
        if (edit.isPending || Object.values(problems).some((problem) => problem !== null)) return;
        save({
          input_usd_per_million: readMoney(incoming),
          output_usd_per_million: readMoney(outgoing),
          cached_usd_per_million: readMoney(cached),
          ...(context.trim() !== "" && { context_tokens: size }),
        });
      }}
    >
      {model.price_provenance === "unknown" && <p>Its price is not known. Enter it, so that a firm limit can hold.</p>}
      <div className={styles.pair}>
        <TextField label="In" hint="$ per million" inputMode="decimal" value={incoming} onChange={(event) => setIncoming(event.target.value)} />
        <TextField label="Out" hint="$ per million" inputMode="decimal" value={outgoing} onChange={(event) => setOutgoing(event.target.value)} />
      </div>
      {tried && problems.price && (
        <p className={styles.problem} role="alert">
          {problems.price}
        </p>
      )}
      <TextField
        label="In, for text that repeats"
        hint="$ per million. Leave it empty if there is no lower price."
        inputMode="decimal"
        value={cached}
        onChange={(event) => setCached(event.target.value)}
        problem={tried ? problems.cached : null}
      />
      <TextField
        label="Reads at once"
        hint="In tokens. For a server of your own, enter what you started it with."
        inputMode="numeric"
        value={context}
        onChange={(event) => setContext(event.target.value)}
        problem={tried ? problems.context : null}
      />
      {edit.error && <Problem error={edit.error} />}
      <div className={styles.test}>
        <Button type="submit" size="lesser" busy={edit.isPending}>
          Save them
        </Button>
        {onCancel && <TextButton onClick={onCancel}>Leave them</TextButton>}
        {model.price_provenance === "person" && (
          <TextButton onClick={() => save({ input_usd_per_million: null, output_usd_per_million: null, cached_usd_per_million: null })}>
            Go back to the gateway’s price
          </TextButton>
        )}
      </div>
    </form>
  );
}
