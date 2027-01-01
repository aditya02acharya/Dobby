import styles from "./Bench.module.css";

/** How a page reaches the people it was made for, who have no Dobby. */
export function GiveIt({ printed }: { printed: boolean }) {
  return (
    <section className={styles.give} aria-label="Give it to somebody">
      <h3>Give it to somebody</h3>
      <p>On a computer: send the file, save it, and open it with a double click. It works without the internet.</p>
      <p>On a tablet: open it once yourself first. Some show such a file only as a preview, in which nothing can be pressed.</p>
      <p>{printed ? "On paper: the PDF has the same questions, with a sheet of answers. It always works." : "On paper: open the page and print it. It always works."}</p>
      <p>Dobby cannot see what they do in it.</p>
    </section>
  );
}
