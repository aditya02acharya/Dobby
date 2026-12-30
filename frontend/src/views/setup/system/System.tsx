import type { SearchProvider, SystemStatus } from "@/api/contract";
import { useSystem } from "@/api/setup";
import { Button } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { list, numberWord } from "@/lib/words";
import setup from "../Setup.module.css";
import { SigningIn } from "./SigningIn";
import styles from "./System.module.css";

const hasTrouble = ({ configured, healthy }: SearchProvider) => configured && healthy === false;

export function System() {
  const system = useSystem();
  return (
    <Loaded query={system} reading="Asking every part">
      {(status) => {
        const trouble = status.parts.filter((part) => !part.ok);
        const searching = status.search.filter(hasTrouble);
        const unset = status.search.filter((each) => !each.configured);
        const reduced = reducedWords(status);
        return (
          <>
            {/* Looking again changes nothing else on the page, so the answer is read out. */}
            <div aria-live="polite">
              <Section
                title={summary(status)}
                aside={
                  <Button size="lesser" busy={system.isFetching} onClick={() => void system.refetch()}>
                    Look again
                  </Button>
                }
              >
                {trouble.length + searching.length > 0 && (
                  <dl className={styles.parts}>
                    {trouble.map(({ name, detail }) => (
                      <Line key={name} name={name} word="Stopped">
                        {detail}
                      </Line>
                    ))}
                    {searching.map(({ key, detail }) => (
                      <Line key={key} name={`Search with ${names[key] ?? key}`} word="Having trouble">
                        {detail}
                      </Line>
                    ))}
                  </dl>
                )}
                {reduced && <p className={setup.note}>{reduced}</p>}
                {!status.email_ready && (
                  <p className={setup.note}>
                    Dobby cannot send email. Whoever runs it sets DOBBY_SMTP_HOST and the settings beside it in the file .env, and starts it again.
                  </p>
                )}
              </Section>
            </div>
            <SigningIn />
            {unset.length > 0 && (
              <details className={styles.unset}>
                <summary>Other ways to search the web</summary>
                <dl className={styles.parts}>
                  {unset.map(({ key }) => (
                    <div key={key}>
                      <dt>{names[key] ?? key}</dt>
                      <dd>
                        {key === "searxng" ? "It comes with Dobby and needs no key." : `A key in ${key.toUpperCase()}_API_KEY, in the file .env, turns it on.`}
                      </dd>
                    </div>
                  ))}
                </dl>
              </details>
            )}
            <p className={`quiet small ${styles.version}`}>Version {status.version}</p>
          </>
        );
      }}
    </Loaded>
  );
}

function summary({ parts, search }: SystemStatus): string {
  const stopped = parts.filter((part) => !part.ok).map((part) => `the ${part.name.toLowerCase()}`);
  if (stopped.length === 0) return search.some(hasTrouble) ? "Every part is working, but searching the web has trouble." : "Every part is working.";
  return `${numberWord(stopped.length)} ${stopped.length === 1 ? "part has" : "parts have"} stopped: ${list(stopped)}.`;
}

/** Only what is wrong has a line. */
function Line({ name, word, children }: { name: string; word: string; children: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>
        <strong>{word}.</strong> {children}
      </dd>
    </div>
  );
}

/** What the server says when nothing is missing. Any other words are shown, whatever the level. */
const HELD = "Every attempt to get out of the sandbox was refused.";

/** How the programs that Dobby writes are held, where that is weaker than it could be. */
function reducedWords({ isolation, isolation_detail: detail, parts }: SystemStatus): string {
  // While the sandbox does not answer, its own line says so.
  if (isolation === "unknown" && parts.some((part) => part.name === "Sandbox" && !part.ok)) return "";
  return detail.replace(HELD, "").trim();
}

const names: Record<string, string> = { searxng: "SearXNG", tavily: "Tavily", exa: "Exa", brave: "Brave Search" };
