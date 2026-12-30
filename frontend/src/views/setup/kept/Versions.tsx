import type { Kept } from "@/api/contract";
import { useKeptVersions, useRevertKept } from "@/api/learning";
import { TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Problem } from "@/components/Said";
import { When } from "@/components/When";
import styles from "./Kept.module.css";
import { forWords } from "./words";

/** How it read before each change, and the way back. Nothing where only the present wording may be seen. */
export function Versions({ kept, onDone }: { kept: Kept; onDone: () => void }) {
  const versions = useKeptVersions(kept.id);
  const revert = useRevertKept();
  return (
    <Loaded query={versions} reading="Reading its earlier wording">
      {([, ...earlier]) =>
        earlier.length > 0 && (
          <section className={styles.versions} aria-label="Earlier wording">
            <h3>Earlier wording</h3>
            <ol>
              {earlier.map((version) => (
                <li key={version.version}>
                  <p>{version.text}</p>
                  <p className="quiet small">
                    {forWords(version)} Written by {version.author}, <When at={version.created_at} />.
                  </p>
                  <TextButton
                    aria-label={`Go back to this: ${version.text}`}
                    disabled={revert.isPending}
                    onClick={() => revert.mutate({ id: kept.id, version: version.version }, { onSuccess: onDone })}
                  >
                    Go back to this
                  </TextButton>
                </li>
              ))}
            </ol>
            {revert.error && <Problem error={revert.error} />}
          </section>
        )
      }
    </Loaded>
  );
}
