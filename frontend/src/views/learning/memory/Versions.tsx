import { useMemoryVersions, useRevertMemory } from "@/api/learning";
import type { Memory, MemoryStatus, MemoryVersion } from "@/api/contract";
import { Button } from "@/components/Button";
import { Differences } from "@/components/Differences";
import { Loaded } from "@/components/Loaded";
import { Problem } from "@/components/Said";
import { When } from "@/components/When";
import { compareTexts } from "@/lib/diff";
import styles from "../Learning.module.css";
import { appliesWords } from "./words";

const STATUS: Record<MemoryStatus, string> = { candidate: "Waiting for a decision", active: "In use", retired: "Set aside" };

/** How it read before each change, and the way back. */
export function Versions({ memory, mayChange, onDone }: { memory: Memory; mayChange: boolean; onDone: () => void }) {
  const versions = useMemoryVersions(memory.id);
  const revert = useRevertMemory();
  return (
    <Loaded query={versions} reading="Reading its earlier wording">
      {(all) => (
        <>
          {all.length < 2 && <p>It has not been changed.</p>}
          <ol className={styles.versions}>
            {all.map((version, index) => (
              <li key={version.version}>
                <p>
                  <Wording version={version} before={all[index + 1]} />
                </p>
                <p className="quiet small">
                  {appliesWords(version)} {STATUS[version.status]}. Written by {version.author}, <When at={version.created_at} />.
                </p>
                {mayChange && index > 0 && (
                  <Button
                    size="lesser"
                    busy={revert.isPending}
                    aria-label={`Go back to this: ${version.text}`}
                    onClick={() => revert.mutate({ id: memory.id, version: version.version }, { onSuccess: onDone })}
                  >
                    Go back to this
                  </Button>
                )}
              </li>
            ))}
          </ol>
          {revert.error && <Problem error={revert.error} />}
        </>
      )}
    </Loaded>
  );
}

function Wording({ version, before }: { version: MemoryVersion; before: MemoryVersion | undefined }) {
  return before ? <Differences stretches={compareTexts(before.text, version.text)} /> : version.text;
}
