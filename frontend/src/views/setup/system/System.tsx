import type { SearchProvider, SystemStatus } from "@/api/contract";
import { useSystem } from "@/api/setup";
import { Button } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { list, numberWord } from "@/lib/words";
import setup from "../Setup.module.css";
import { SigningIn } from "./SigningIn";
import styles from "./System.module.css";

export function System() {
  const system = useSystem();
  return (
    <Loaded query={system} reading="Asking every part">
      {(status) => (
        <>
          <p className={setup.lead} role="status">
            {summary(status)}
          </p>
          <Section
            title="Parts of Dobby"
            aside={
              <Button size="lesser" busy={system.isFetching} onClick={() => void system.refetch()}>
                Look again
              </Button>
            }
          >
            <dl className={styles.parts}>
              {status.parts.map((part) => (
                <Line key={part.name} name={part.name} working={part.ok} word={part.ok ? "Working" : "Stopped"}>
                  {part.detail}
                </Line>
              ))}
            </dl>
          </Section>
          <SigningIn />
          <Section title="How programs are held">
            <Isolation status={status} />
          </Section>
          <Section title="Searching the web">
            <dl className={styles.parts}>
              {status.search.map((provider) => (
                <Line key={provider.key} name={names[provider.key] ?? provider.key} working={provider.healthy} word={searchWord(provider)}>
                  {provider.detail.replace(/^Running\. /, "") || missingKey(provider)}
                </Line>
              ))}
            </dl>
          </Section>
          <Section title="Sending email">
            <p className={setup.note}>
              {status.email_ready
                ? "Dobby can send email. It asks before it does, as the limits say."
                : "Dobby cannot send email yet. Whoever runs it sets DOBBY_SMTP_HOST and the settings beside it in the file .env, and starts it again."}
            </p>
          </Section>
          <p className={`quiet small ${styles.version}`}>Version {status.version}</p>
        </>
      )}
    </Loaded>
  );
}

function summary({ parts }: SystemStatus): string {
  const stopped = parts.filter((part) => !part.ok).map((part) => `the ${part.name.toLowerCase()}`);
  if (stopped.length === 0) return "Every part is working.";
  return `${numberWord(stopped.length)} ${stopped.length === 1 ? "part has" : "parts have"} stopped: ${list(stopped)}.`;
}

/** `working` is null for something nobody set up, which is not a fault. Only a fault stands out. */
function Line({ name, working, word, children }: { name: string; working: boolean | null; word: string; children: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>
        {working === false ? <strong>{word}.</strong> : `${word}.`} {children}
      </dd>
    </div>
  );
}

const holds: Record<string, string> = {
  "container+landlock": "Programs that Dobby writes are held twice: by a container, and by the kernel inside it.",
  container: "Programs that Dobby writes are held by a container, and by nothing else.",
  unknown: "Nobody knows at the moment how programs that Dobby writes are held.",
};

function Isolation({ status }: { status: SystemStatus }) {
  return (
    <div className={styles.isolation}>
      <p className={styles.holds}>{holds[status.isolation] ?? status.isolation}</p>
      <p>{status.isolation_detail}</p>
      <p className="quiet">
        A container shares the kernel of this computer. It is a good fence for work that you ask for, and it is not made for
        programs written to break out.
      </p>
    </div>
  );
}

const names: Record<string, string> = { searxng: "SearXNG", tavily: "Tavily", exa: "Exa", brave: "Brave Search" };

function searchWord({ configured, healthy }: SearchProvider): string {
  if (!configured) return "Not set up";
  return healthy === null ? "Not tried yet" : healthy ? "Working" : "Having trouble";
}

function missingKey({ key, configured }: SearchProvider): string {
  if (configured) return "";
  return key === "searxng" ? "It comes with Dobby and needs no key." : `A key in ${key.toUpperCase()}_API_KEY, in the file .env, turns it on.`;
}
