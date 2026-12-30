import { useState } from "react";
import { Button, TextButton } from "@/components/Button";
import { TextArea } from "@/components/Field";
import { Said } from "@/components/Said";
import { isAddress } from "./paste";
import styles from "./Provider.module.css";
import { FileButton } from "./SecretField";
import type { Provider } from "./useProvider";

/** One field for whatever the person has. A paste is read at once, so a secret is never on the screen. */
export function PasteField({ provider, onList }: { provider: Provider; onList: () => void }) {
  const [text, setText] = useState("");
  const read = (what: string) => {
    if (what.trim() === "") return;
    setText("");
    void provider.read(what);
  };
  return (
    <div className={styles.paste}>
      <TextArea
        label="Paste a key, an address or a key file"
        hint="Dobby looks at what kind it is, here on your own server. Nothing goes to anyone else until you say so."
        rows={2}
        autoComplete="off"
        spellCheck={false}
        value={text}
        data-secret={(text.length > 7 && !isAddress(text)) || undefined}
        onChange={(event) => setText(event.target.value)}
        onPaste={(event) => {
          const pasted = event.clipboardData.getData("text");
          if (text !== "" || pasted === "") return;
          event.preventDefault();
          read(pasted);
        }}
        onDrop={(event) => {
          const [file] = event.dataTransfer.files;
          if (!file) return;
          event.preventDefault();
          void file.text().then(read);
        }}
        onKeyDown={(event) => {
          if (event.key !== "Enter" || event.shiftKey) return;
          event.preventDefault();
          read(text);
        }}
      />
      {provider.reading && <Said>Looking at it</Said>}
      <p className={styles.others}>
        {text !== "" && (
          <Button size="lesser" onClick={() => read(text)}>
            Go on with this
          </Button>
        )}
        <FileButton accept=".json,.pem,.key,.txt,.env" onText={read} />
        <TextButton onClick={onList}>Choose a service from the list</TextButton>
      </p>
    </div>
  );
}
