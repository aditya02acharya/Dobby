import type { ReactNode } from "react";
import { Fragment } from "react";
import { Address } from "@/components/Address";
import { Difference, Differences } from "@/components/Differences";
import { DownloadLink } from "@/components/DownloadLink";
import { Sheet } from "@/components/Sheet";
import styles from "./Approval.module.css";
import type { Comparison } from "./compare";
import type { Content } from "./content";
import { readAttached, readValues } from "./content";
import type { Stage } from "./stage";

const KIND: Record<Content["kind"], string> = {
  email: "The email",
  request: "The request",
  call: "What the tool is given",
  text: "The content",
};

/** Exactly what would leave. Crop marks go round this and nothing else. */
export function AsSent({ content, files, crop }: { content: Content; files: readonly (string | null)[]; crop: Stage["crop"] }) {
  const values = content.kind === "email" ? null : readValues(content.body);
  return (
    <Sheet
      role="article"
      aria-label={KIND[content.kind]}
      className={styles.sheet}
      {...(crop && { crop: crop.marks, cropWords: crop.words })}
    >
      <Head content={content}>{(field) => <Plain field={field} files={files} />}</Head>
      {values ? (
        <table className={styles.values}>
          <thead className="visually-hidden">
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Value</th>
            </tr>
          </thead>
          <tbody>
            {values.map(({ name, value }) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td>{value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <Body content={content}>{content.body}</Body>
      )}
    </Sheet>
  );
}

/** What differs from the version before. No crop marks: this mixture is not what would leave. */
export function AsChanged({ content, files, comparison }: { content: Content; files: readonly (string | null)[]; comparison: Comparison }) {
  return (
    <Sheet role="article" aria-label={`${KIND[content.kind]}, with its changes`} className={styles.sheet}>
      <Head content={{ ...content, fields: [...content.fields, ...comparison.dropped] }}>
        {(field) => {
          const change = comparison.byField.get(field.key);
          if (!change) return <Plain field={field} files={files} />;
          return (
            <span className={styles.lines} data-change={change.number} tabIndex={-1}>
              {change.stretches.length > 0 ? <Differences stretches={change.stretches} /> : field.value}
              <ChangeNumber number={change.number} />
              {field.key === "attached" && !comparison.dropped.includes(field) && (
                <span className={styles.files}>
                  Open <FileNames value={field.value} files={files} />
                </span>
              )}
            </span>
          );
        }}
      </Head>
      <Body content={content}>
        {comparison.body.map(({ stretch, number }, index) =>
          number === undefined ? (
            stretch.after
          ) : (
            // oxlint-disable-next-line react/no-array-index-key -- a stretch is only its place in the text
            <span key={index} data-change={number} tabIndex={-1}>
              <Difference {...stretch} />
              <ChangeNumber number={number} />
            </span>
          ),
        )}
      </Body>
    </Sheet>
  );
}

function ChangeNumber({ number }: { number: number }) {
  return (
    <sup className={styles.number}>
      <span className="visually-hidden">Change </span>
      {number}
    </sup>
  );
}

function Head({ content, children }: { content: Content; children: (field: Content["fields"][number]) => ReactNode }) {
  if (content.fields.length === 0) return null;
  return (
    <dl className={styles.letterhead}>
      {content.fields.map((field) => (
        <div key={field.key} data-field={field.key}>
          <dt>{field.label}</dt>
          <dd>{children(field)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Plain({ field, files }: { field: Content["fields"][number]; files: readonly (string | null)[] }) {
  if (field.key === "attached") return <FileNames value={field.value} files={files} />;
  return field.key === "address" ? <Address>{field.value}</Address> : field.value;
}

/** Each file can be opened as it would leave, where Dobby knows which version of a result it was made from. */
function FileNames({ value, files }: { value: string; files: readonly (string | null)[] }) {
  return value.split("\n").map((line, index) => {
    const name = readAttached(line)?.name ?? line;
    const href = files[index];
    return (
      <Fragment key={line}>
        {index > 0 && ", "}
        {href ? <DownloadLink href={href}>{name}</DownloadLink> : name}
      </Fragment>
    );
  });
}

function Body({ content, children }: { content: Content; children: ReactNode }) {
  if (content.body === "") return <p className={styles.empty}>There is no text.</p>;
  // What a program receives is shown letter by letter. What a person receives is shown to be read.
  return <div className={content.kind === "email" || content.kind === "text" ? styles.prose : styles.exact}>{children}</div>;
}
