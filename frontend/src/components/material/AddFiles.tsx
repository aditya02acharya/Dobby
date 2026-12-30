import { foldersOf } from "@/lib/folder";
import type { Handing, Item } from "./handing";
import styles from "./Material.module.css";

export interface AddFilesProps {
  hand: Handing;
  words?: string;
  /** False where a folder would be one link too many. It can still be dropped. */
  folders?: boolean;
  /** What is known of these files already. */
  more?: Partial<Item>;
  onAdded?: () => void;
}

/** "Add files or a folder". The camera is among the choices of a phone; folders are not. */
export function AddFiles({ hand, words = "Add files", folders = true, more, onAdded }: AddFilesProps) {
  const add = (files: File[]) => {
    hand.add(files, more);
    onAdded?.();
  };
  return (
    <>
      <Chooser words={words} onChosen={add} />
      {folders && (
        <span className="wide-only">
          {" or "}
          <Chooser words="a folder" folder onChosen={(files) => foldersOf(files).forEach((each) => void hand.addFolder(each))} />
        </span>
      )}
    </>
  );
}

function Chooser({ words, folder = false, onChosen }: { words: string; folder?: boolean; onChosen: (files: File[]) => void }) {
  return (
    <label className={styles.add}>
      <input
        type="file"
        multiple
        webkitdirectory={folder ? "" : undefined}
        className="visually-hidden"
        onChange={(event) => {
          onChosen(Array.from(event.target.files ?? []));
          event.target.value = ""; // so that the same file can be chosen again after removing it
        }}
      />
      <span>{words}</span>
    </label>
  );
}
