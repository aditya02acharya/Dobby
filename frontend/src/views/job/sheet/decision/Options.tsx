import type { Choice, ChoiceOption, ChoiceValue } from "@/api/contract";
import { capitalised } from "./words";
import { useProof } from "../../proof";
import styles from "./Decision.module.css";

/** "1,160 €" stays on one line. */
const SHORT_UNIT = /(\d) (?=\S{1,3}$)/;

/** One row for each option, as they come out. A value opens where it is from. */
export function Options({ choice }: { choice: Choice }) {
  const judged = choice.options.flatMap((option) =>
    option.values.flatMap(({ reason }, at) => (reason ? [{ what: `${capitalised(choice.criteria[at]!.name)} of ${option.name}`, reason }] : [])),
  );
  return (
    <>
      <div className={styles.scroll}>
        <table className={styles.options}>
          <thead>
            <tr>
              <td aria-hidden="true" />
              {choice.criteria.map(({ name }) => (
                <th key={name} scope="col">
                  {capitalised(name)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {choice.options.map((option) => (
              <tr key={option.name} data-first={option.name === choice.winner || undefined} data-out={option.out !== "" || undefined}>
                <th scope="row">
                  {option.name}
                  <Note option={option} />
                </th>
                {option.values.map((value, at) => (
                  <td key={choice.criteria[at]!.name}>
                    <Value value={value} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {judged.length > 0 && (
        <ul className={styles.judged}>
          {judged.map(({ what, reason }) => (
            <li key={what}>{`${what} is Dobby’s judgement: ${reason}`}</li>
          ))}
        </ul>
      )}
    </>
  );
}

/** Why an option can be forgotten. */
function Note({ option }: { option: ChoiceOption }) {
  const said = option.out || (option.beaten_by && `Nowhere better than ${option.beaten_by}`);
  return said ? <span>{said}</span> : null;
}

function Value({ value }: { value: ChoiceValue }) {
  const { search, go, open } = useProof();
  const { claim, reason } = value;
  const text = value.text.replace(SHORT_UNIT, "$1\u00a0");
  if (!text) return <span className="quiet">Not known</span>;
  if (claim === null) return <span className={reason ? styles.guess : undefined}>{text}</span>;
  return (
    <button
      type="button"
      aria-label={`${text}. Where this is from`}
      aria-pressed={search.claim === claim}
      onClick={() => {
        go({ claim, check: undefined });
        open("evidence");
      }}
    >
      {text}
    </button>
  );
}
