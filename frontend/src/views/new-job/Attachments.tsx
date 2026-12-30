import type { FileInfo } from "@/api/contract";
import type { Upload } from "@/api/uploads";
import { TextButton } from "@/components/Button";
import styles from "./Attachments.module.css";

export interface AttachmentsProps {
  files: readonly FileInfo[];
  uploads: readonly Upload[];
  onAdd: (files: File[]) => void;
  onRemove: (id: string) => void;
  onRetry: (upload: Upload) => void;
  onDrop: (key: number) => void;
}

/** The files that go with the brief, and whether Dobby could read each of them. */
export function Attachments({ files, uploads, onAdd, onRemove, onRetry, onDrop }: AttachmentsProps) {
  return (
    <div className={styles.attachments}>
      {(files.length > 0 || uploads.length > 0) && (
        <ul className={styles.files} aria-label="Files">
          {files.map((file) => (
            <li key={file.id} className={styles.file}>
              <span className={styles.name}>{file.name}</span>
              <span className={styles.state}>
                {file.readable ? `${sizeWords(file.size_bytes)}, read` : <strong>{file.note || "It could not be read."}</strong>}
              </span>
              <TextButton className="small" aria-label={`Remove ${file.name}`} onClick={() => onRemove(file.id)}>
                Remove
              </TextButton>
            </li>
          ))}
          {uploads.map((upload) => (
            <li key={`upload-${upload.key}`} className={styles.file}>
              <span className={styles.name}>{upload.file.name}</span>
              <span className={styles.state} role="status">
                {upload.error ? <strong>{upload.error.message}</strong> : `${sizeWords(upload.file.size)}, being sent and read`}
              </span>
              <span className={styles.acts}>
                {upload.error && (
                  <TextButton className="small" aria-label={`Try ${upload.file.name} again`} onClick={() => onRetry(upload)}>
                    Try again
                  </TextButton>
                )}
                {upload.error && (
                  <TextButton className="small" aria-label={`Leave out ${upload.file.name}`} onClick={() => onDrop(upload.key)}>
                    Leave out
                  </TextButton>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="small">
        <label className={styles.add}>
          <input
            type="file"
            multiple
            className="visually-hidden"
            onChange={(event) => {
              onAdd(Array.from(event.target.files ?? []));
              event.target.value = ""; // so that the same file can be chosen again after removing it
            }}
          />
          <span>Add files</span>
        </label>
        <span className="quiet wide-only"> or drop them anywhere on this sheet</span>
      </p>
    </div>
  );
}

function sizeWords(bytes: number): string {
  if (bytes < 1_000) return `${bytes} bytes`;
  return bytes < 1_000_000 ? `${Math.round(bytes / 1_000)} kB` : `${(bytes / 1_000_000).toFixed(1)} MB`;
}
