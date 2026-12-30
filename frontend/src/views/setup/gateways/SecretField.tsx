import type { ReactNode } from "react";
import { TextButton } from "@/components/Button";
import { Field, TextField } from "@/components/Field";
import styles from "./Provider.module.css";

export interface SecretFieldProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** What is said of the one that is stored, such as "The stored key ends in 9z8y". */
  stored?: string | undefined;
  hint?: ReactNode;
  problem?: string | undefined;
}

/** For a secret of one line. */
export function SecretField({ label, value, onChange, stored, hint, problem }: SecretFieldProps) {
  return (
    <TextField
      label={label}
      type="password"
      autoComplete="off"
      spellCheck={false}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      hint={stored ? `${stored}. Leave this empty to keep it.` : (hint ?? "It is stored encrypted, and never shown again.")}
      problem={problem}
    />
  );
}

/** For a secret that comes as a file. Its text is not shown, because it would be long and still secret. */
export function SecretFile({ label, value, onChange, stored, hint, problem, accept }: SecretFieldProps & { accept: string }) {
  if (value !== "") {
    return (
      <div>
        <p className={styles.label}>{label}</p>
        <p>
          {`It is here, ${value.length.toLocaleString("en-GB")} characters long. `}
          <TextButton onClick={() => onChange("")}>Take another</TextButton>
        </p>
      </div>
    );
  }
  return (
    <div className={styles.file}>
      <Field label={label} hint={stored ? `${stored}. Leave this empty to keep it.` : hint} problem={problem}>
        {(control) => (
          <textarea {...control} rows={2} data-secret autoComplete="off" spellCheck={false} value={value} onChange={(event) => onChange(event.target.value.trim())} />
        )}
      </Field>
      <FileButton accept={accept} onText={onChange} />
    </div>
  );
}

const LARGEST = 20_000; // what the server reads

export function FileButton({ accept, onText }: { accept: string; onText: (text: string) => void }) {
  return (
    <label className={styles.choose}>
      <input
        type="file"
        accept={accept}
        className="visually-hidden"
        onChange={(event) => {
          const [file] = event.target.files ?? [];
          event.target.value = "";
          if (file) void file.slice(0, LARGEST).text().then((text) => onText(text.trim()));
        }}
      />
      <span>Choose a file</span>
    </label>
  );
}
