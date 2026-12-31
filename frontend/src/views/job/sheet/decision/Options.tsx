import type { Choice, ChoiceCriterion, ChoiceOption, ChoiceValue } from "@/api/contract";
import { useIsPhone } from "@/lib/useMediaQuery";
import { capitalised } from "./words";
import { useProof } from "../../proof";
import styles from "./Decision.module.css";
import { LimitLine, Scale } from "./Scale";

/** "1,160 €" stays on one line. */
const SHORT_UNIT = /(\d) (?=\S{1,3}$)/;

/** One row for each option, as they come out. A value opens where it is from. */
export function Options({ choice }: { choice: Choice }) {
  const isPhone = useIsPhone();
  const judged = choice.options.flatMap((option) =>
    option.values.flatMap(({ reason }, at) => (reason ? [{ what: `${capitalised(choice.criteria[at]!.name)} of ${option.name}`, reason }] : [])),
  );
  return (
    <>
      {isPhone ? <ByCriterion choice={choice} /> : <ByOption choice={choice} />}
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

function ByOption({ choice }: { choice: Choice }) {
  return (
    <div className={styles.scroll}>
      <table className={styles.options}>
        <thead>
          <tr>
            <td aria-hidden="true" />
            {choice.criteria.map((criterion) => (
              <th key={criterion.name} scope="col">
                <Head criterion={criterion} />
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
                <Cell key={choice.criteria[at]!.name} value={value} criterion={choice.criteria[at]!} />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** On a phone the options stand under one another in each thing that counts, so that nothing has to be moved sideways to compare. */
function ByCriterion({ choice }: { choice: Choice }) {
  const out = choice.options.filter((option) => option.out || option.beaten_by);
  return (
    <div className={styles.byCriterion}>
      {choice.criteria.map((criterion, at) => (
        <table key={criterion.name} className={styles.options}>
          <caption>
            <Head criterion={criterion} />
          </caption>
          <tbody>
            {choice.options.map((option) => (
              <tr key={option.name} data-first={option.name === choice.winner || undefined} data-out={option.out !== "" || undefined}>
                <th scope="row">{option.name}</th>
                <Cell value={option.values[at]!} criterion={criterion} />
              </tr>
            ))}
          </tbody>
        </table>
      ))}
      {out.length > 0 && (
        <ul className="small">
          {out.map((option) => (
            <li key={option.name}>
              {option.name}: <Note option={option} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Head({ criterion: { name, limit, less_is_better: less } }: { criterion: ChoiceCriterion }) {
  return (
    <>
      <b>{capitalised(name)}</b>
      {limit ? <span className={styles.limit}>{limit.replace(SHORT_UNIT, "$1\u00a0")}</span> : less !== null && <span>{less ? "less is better" : "more is better"}</span>}
    </>
  );
}

function Cell({ value, criterion }: { value: ChoiceValue; criterion: ChoiceCriterion }) {
  return (
    <td data-placed={value.at.length > 0 || undefined}>
      <Value value={value} />
      <Scale at={value.at} judged={value.reason !== ""} />
      {criterion.limit_at !== null && <LimitLine at={criterion.limit_at} />}
    </td>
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
