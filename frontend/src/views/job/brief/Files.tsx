import { apiPath } from "@/api/http";
import { useProof } from "../proof";
import styles from "./Brief.module.css";

/** What the person supplied. A file Dobby could not read says so, because its content is then missing. */
export function Files() {
  const { files, lessons_used: lessons } = useProof().job;
  if (files.length === 0 && lessons.length === 0) return null;
  return (
    <>
      {files.length > 0 && (
        <section className={styles.part} aria-label="Your files">
          <h3>Your files</h3>
          <ul className={styles.files}>
            {files.map((file) => (
              <li key={file.id}>
                <a href={apiPath(["files", file.id, "content"])} target="_blank" rel="noopener">
                  {file.name}
                </a>
                {!file.readable && <strong>{file.note || "Dobby cannot read it."}</strong>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {lessons.length > 0 && (
        <section className={styles.part} aria-label="Learned from earlier jobs">
          <h3>Learned from earlier jobs</h3>
          <ul className={styles.files}>
            {lessons.map((lesson) => (
              <li key={lesson}>{lesson}</li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
