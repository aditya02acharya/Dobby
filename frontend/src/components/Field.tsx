import type { ComponentProps, ReactNode } from "react";
import { useId } from "react";
import styles from "./Field.module.css";
import type { WritingAreaProps } from "./WritingArea";
import { WritingArea } from "./WritingArea";

interface FieldBase {
  label: ReactNode;
  /** What to write, or what follows from it. */
  hint?: ReactNode;
  problem?: string | null | undefined;
}

type Control = {
  id: string;
  className: string | undefined;
  "aria-invalid": true | undefined;
  "aria-describedby": string | undefined;
};

/** A label, a control, a hint and a problem, tied together for screen readers. */
export function Field({ label, hint, problem, children }: FieldBase & { children: (control: Control) => ReactNode }) {
  const id = useId();
  const described = [hint && `${id}-hint`, problem && `${id}-problem`].filter(Boolean).join(" ");
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p id={`${id}-hint`} className="quiet small">
          {hint}
        </p>
      )}
      {children({
        id,
        className: styles.control,
        "aria-invalid": problem ? true : undefined,
        "aria-describedby": described || undefined,
      })}
      {problem && (
        <p id={`${id}-problem`} className={styles.problem} role="alert">
          {problem}
        </p>
      )}
    </div>
  );
}

export function TextField({ label, hint, problem, ...input }: FieldBase & ComponentProps<"input">) {
  return (
    <Field label={label} hint={hint} problem={problem}>
      {(control) => <input {...input} {...control} />}
    </Field>
  );
}

export function TextArea({ label, hint, problem, ...input }: FieldBase & WritingAreaProps) {
  return (
    <Field label={label} hint={hint} problem={problem}>
      {(control) => <WritingArea rows={3} {...input} {...control} />}
    </Field>
  );
}

export interface SelectFieldProps<T extends string> extends FieldBase {
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
}

export function SelectField<T extends string>({ label, hint, problem, value, options, onChange }: SelectFieldProps<T>) {
  return (
    <Field label={label} hint={hint} problem={problem}>
      {(control) => (
        <select {...control} value={value} onChange={(event) => onChange(event.target.value as T)}>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

export interface ChoicesProps<T extends string> {
  /** Asks the question. Hidden when the words round it already do. */
  legend: string;
  hideLegend?: boolean;
  value: T | null;
  options: readonly { value: T; label: ReactNode; hint?: ReactNode }[];
  onChange: (value: T) => void;
}

/** One of a few, all visible. */
export function Choices<T extends string>({ legend, hideLegend, value, options, onChange }: ChoicesProps<T>) {
  const name = useId();
  return (
    <fieldset className={styles.choices}>
      <legend className={hideLegend ? "visually-hidden" : undefined}>{legend}</legend>
      {options.map((option) => (
        <label key={option.value} className={styles.choice}>
          <input
            type="radio"
            name={name}
            value={option.value}
            checked={option.value === value}
            onChange={() => onChange(option.value)}
          />
          <span>
            {option.label}
            {option.hint && <span className={styles.aside}>{option.hint}</span>}
          </span>
        </label>
      ))}
    </fieldset>
  );
}

/** Something that is on or off. */
export function Tick({ label, hint, ...input }: { label: ReactNode; hint?: ReactNode } & Omit<ComponentProps<"input">, "type">) {
  return (
    <label className={styles.choice}>
      <input {...input} type="checkbox" />
      <span>
        {label}
        {hint && <span className={styles.aside}>{hint}</span>}
      </span>
    </label>
  );
}
