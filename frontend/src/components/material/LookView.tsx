import type { Letters, Look, LookLayout } from "@/api/contract";
import styles from "./Material.module.css";

/** Seen at once, and enough to tell whether it is the right file. */
const SHOWN = 6;

/** The colours, letters and layouts that a result will have, with neutral words in them. */
export function LookView({ look }: { look: Look }) {
  const { colours, heading, body, layouts, ratio } = look;
  const absent = [...new Set([heading, body].filter(({ face, installed }) => face && !installed).map(({ face }) => face))];
  return (
    <div className={styles.look}>
      <div className={styles.letters}>
        <ul className={styles.colours} aria-label="Colours">
          {colours.map(({ name, value }) => (
            <li key={`${name} ${value}`} style={{ background: value }} title={value}>
              <span className="visually-hidden">{value}</span>
            </li>
          ))}
        </ul>
        <p>
          <Face letters={heading} what="titles" />
          {body.face !== heading.face && <Face letters={body} what="text" />}
        </p>
      </div>
      {look.kind === "slides" && layouts.length > 0 && (
        <ul className={styles.layouts} aria-label="Layouts">
          {layouts.slice(0, SHOWN).map((layout) => (
            <li key={layout.name}>
              <Layout layout={layout} ratio={ratio || 16 / 9} look={look} />
              <span className="small">{layout.name}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="small">
        {look.way === "fill"
          ? `Dobby will build on this file itself${look.kind === "slides" ? ", with its own slide master" : ""}, so your colleagues can edit the result as usual.`
          : "Its layouts are nearly empty, so Dobby takes its colours and letters and places the words itself."}
        {absent.map((face) => (
          <strong key={face}>{` ${face} is not installed here. Lines may break differently on your computer.`}</strong>
        ))}
        {look.notes.map((note) => ` ${note}`)}
      </p>
    </div>
  );
}

function Face({ letters: { face }, what }: { letters: Letters; what: string }) {
  return face && <span style={{ fontFamily: `"${face.replaceAll('"', "")}", var(--sans)` }}>{`${face} for ${what}`}</span>;
}

const WORDS: Record<string, string> = { title: "Title", body: "Text", picture: "Picture", footer: "" };

const percent = (part: number) => `${Math.min(1, Math.max(0, part)) * 100}%`;

/** One slide, drawn from its boxes. The colours are the file's own, so the words take one that can be read on them. */
function Layout({ layout, ratio, look }: { layout: LookLayout; ratio: number; look: Look }) {
  const background = layout.background || "#ffffff";
  const ink = isDark(background) ? "#ffffff" : "#1c1c1c";
  return (
    <div className={styles.slide} style={{ aspectRatio: String(ratio), background, color: ink }} aria-hidden="true">
      {layout.boxes.map((box) => (
        <span
          key={`${box.role} ${box.x} ${box.y}`}
          data-role={box.role}
          style={{ left: percent(box.x), top: percent(box.y), width: percent(box.w), height: percent(box.h), fontFamily: `"${(box.role === "title" ? look.heading : look.body).face.replaceAll('"', "")}", var(--sans)` }}
        >
          {WORDS[box.role] ?? ""}
        </span>
      ))}
    </div>
  );
}

function isDark(colour: string): boolean {
  const [, digits] = /^#([\da-f]{6})$/i.exec(colour) ?? [];
  if (!digits) return false;
  const [red = 0, green = 0, blue = 0] = [0, 2, 4].map((from) => Number.parseInt(digits.slice(from, from + 2), 16));
  return red * 0.299 + green * 0.587 + blue * 0.114 < 140;
}
