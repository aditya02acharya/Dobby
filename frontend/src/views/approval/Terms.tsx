import type { ReactNode } from "react";
import { useState } from "react";
import type { Action, JobDetail } from "@/api/contract";
import { downloadUrl } from "@/api/deliverables";
import { Address } from "@/components/Address";
import { TextButton } from "@/components/Button";
import { future } from "@/lib/time";
import styles from "./Approval.module.css";
import type { Change } from "./compare";
import type { Content } from "./content";
import { readAttached } from "./content";
import type { Effect } from "./effect";
import { readRemarks } from "./effect";

const HOW_OFTEN: Partial<Record<Action["tool"], string>> = { email: "by email, once", web_request: "with one web request" };
const VERBS: Record<Action["verb"], string> = {
  inspect: "Read",
  draft: "Draft",
  change: "Change something",
  share: "Share",
  publish: "Publish",
  spend: "Spend money",
};

export interface TermsProps {
  job: JobDetail;
  action: Action;
  content: Content;
  effect: Effect;
  /** Changes that are not in the text itself, by field. */
  changed: ReadonlyMap<string, Change>;
  open: boolean;
  now: number;
}

/** What a person agrees to besides the content: who gets it, how often, on what terms and until when. */
export function Terms({ job, action, content, effect, changed, open, now }: TermsProps) {
  const field = (key: string) => content.fields.find((each) => each.key === key)?.value;
  const files = field("attached")?.split("\n") ?? [];
  const from = field("from");
  return (
    <dl className={styles.facts}>
      <Fact name="Action">
        {VERBS[action.verb]}, {HOW_OFTEN[action.tool] ?? "in a connected system, once"}
      </Fact>
      <Fact name="To" change={changed.get("to") ?? changed.get("address") ?? changed.get("destination")}>
        <Destination action={action} />
      </Fact>
      {from && <Fact name="From">{from}</Fact>}
      {files.length > 0 && (
        <Fact name="Attached" change={changed.get("attached")}>
          <ul>
            {files.map((line, index) => (
              <li key={line}>
                <AttachedFile job={job.id} line={line} source={attachmentSource(action, index)} />
              </li>
            ))}
          </ul>
        </Fact>
      )}
      {action.terms && (
        <Fact name="Terms" change={changed.get("terms")}>
          {action.terms}
        </Fact>
      )}
      <Fact name="Undo">{action.reversible ? "It can be undone afterwards" : `Not possible once ${effect.done}`}</Fact>
      {content.afterwards && <Fact name="Afterwards"><Address>{content.afterwards.replace("Afterwards Dobby", "Dobby")}</Address></Fact>}
      {open && action.expires_at && (
        <Fact name="Decide by">
          {capital(future(action.expires_at, now))}. After that Dobby has to ask again
        </Fact>
      )}
    </dl>
  );
}

function capital(words: string): string {
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function Fact({ name, change, children }: { name: string; change?: Change | undefined; children: ReactNode }) {
  return (
    <div>
      <dt>
        {name}
        {change && <span className={styles.changed}>change {change.number}</span>}
      </dt>
      <dd>{children}</dd>
    </div>
  );
}

const SHOWN = 4;

/** Where it goes, whether that is outside, and anything about the address that is easy to miss. */
export function Destination({ action, brief = false }: { action: Action; brief?: boolean }) {
  const [all, setAll] = useState(false);
  const { outside, warnings } = readRemarks(action.destination_note);
  const isWeb = action.destination.includes("://");
  const places = isWeb ? [action.destination] : action.destination.split(", ");
  const shown = all ? places : places.slice(0, brief ? 1 : SHOWN);
  return (
    <>
      <ul className={styles.places}>
        {shown.map((place) => (
          <li key={place}>
            <Place address={place} />
          </li>
        ))}
      </ul>
      {places.length > shown.length && (
        <TextButton onClick={() => setAll(true)}>{brief ? `and ${places.length - 1} more` : `Show all ${places.length}`}</TextButton>
      )}
      {outside && <p className={styles.outside}>{outside}</p>}
      {warnings.map((warning) => (
        <p key={warning} className={styles.warning}>
          <strong>Look twice.</strong> {warning}.
        </p>
      ))}
    </>
  );
}

/** The host is what decides where something goes, so it is printed stronger than the rest. */
function Place({ address }: { address: string }) {
  const [, before = "", host = address, after = ""] = /^([a-z]+:\/\/|[^@]*@)([^/]+)(.*)$/i.exec(address) ?? [];
  return (
    <>
      {before}
      <strong>
        <Address>{host}</Address>
      </strong>
      <Address>{after}</Address>
    </>
  );
}

interface Source {
  deliverable: string;
  version: number;
  format: string;
}

/** The payload says which deliverable each file was made from, in the order of the preview. */
function attachmentSource(action: Action, index: number): Source | null {
  const attachments = action.payload["attachments"];
  const note: unknown = Array.isArray(attachments) ? attachments[index] : null;
  if (typeof note !== "object" || note === null) return null;
  const { deliverable_id: deliverable, version, format } = note as Record<string, unknown>;
  if (typeof deliverable !== "string" || typeof version !== "number") return null;
  return { deliverable, version, format: typeof format === "string" ? format : "" };
}

function AttachedFile({ job, line, source }: { job: string; line: string; source: Source | null }) {
  const file = readAttached(line);
  return (
    <>
      {file?.name ?? line}
      <span className={styles.aside}>
        {file && `Version ${file.version}, ${sizeWords(file.size)}. `}
        {source && <a href={downloadUrl(job, source.deliverable, source.version, source.format)}>Open it</a>}
      </span>
    </>
  );
}

function sizeWords(bytes: number): string {
  if (bytes < 1_000) return `${bytes} bytes`;
  if (bytes < 1_000_000) return `${Math.round(bytes / 1_000)} KB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}
