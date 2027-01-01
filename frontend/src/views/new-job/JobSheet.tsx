import { Link, useNavigate } from "@tanstack/react-router";
import type { FormEvent } from "react";
import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { afterwards } from "@/api/afterwards";
import type { Person, TypicalCost } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { useCreateJob } from "@/api/jobs";
import { useGateways, useModels, usePeople, useSettings } from "@/api/setup";
import { useSaveStanding } from "@/api/standing";
import { BriefLines } from "@/components/BriefLines";
import { Button, TextButton } from "@/components/Button";
import { Field } from "@/components/Field";
import { AddFiles } from "@/components/material/AddFiles";
import type { Item } from "@/components/material/handing";
import { hasToBeSeen, isOnItsWay, itemsAt, letterOf, missing, useHanding } from "@/components/material/handing";
import { MaterialList } from "@/components/material/MaterialList";
import { useDrop } from "@/components/material/useDrop";
import { PlanSentence, planProblem } from "@/components/plan/PlanSentence";
import { Problem } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import type { Caret, Line } from "@/lib/brief";
import { countWritten, linesOf, pasteInto, requestOf, write } from "@/lib/brief";
import { formatMoney } from "@/lib/money";
import type { Paste, PasteKind } from "@/lib/paste";
import type { Plan } from "@/lib/standing";
import { firstPlan } from "@/lib/standing";
import { list } from "@/lib/words";
import { changeDraft, claimDraft, clearDraft, currentDraft, jobFrom, NEW_JOB, setStarting, standingFrom, titleFrom, useDraft, useStarting } from "./draft";
import styles from "./JobSheet.module.css";
import { OneOffer } from "./OneOffer";
import { CannotSee, LimitTerms, ModelTerms, othersOf, PeopleTerms, UsualTerms } from "./Terms";

export interface JobSheetProps {
  me: Person | null;
  /** `docket` stands beside other things. `page` has the page to itself. */
  layout: "docket" | "page";
  size?: "usual" | "large";
  typical: TypicalCost | null;
  /** False where the page itself is called "New job". */
  titled?: boolean;
}

/** A blank brief: one requirement to a line, what goes with it, and one sentence of terms. */
export function JobSheet({ me, layout, size = "usual", typical, titled = true }: JobSheetProps) {
  // Once for each person, and before the draft is read for the first time.
  useState(() => claimDraft(me?.id ?? ""));
  const navigate = useNavigate();
  const draft = useDraft();
  const { items, hand } = useHanding(NEW_JOB);
  const { lines, plan } = draft;
  const people = usePeople().data ?? [];
  const create = useCreateJob();
  const schedule = useSaveStanding();
  const form = useRef<HTMLFormElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [fresh, setFresh] = useState<readonly number[]>([]);
  /** The last paste with the lines before it, as long as nothing was done since. */
  const last = useRef<{ keys: readonly number[]; lines: readonly Line[] } | null>(null);
  const over = useDrop(hand);
  const waiting = useStarting();
  const busy = create.isPending || schedule.isPending || waiting;
  const words = requestOf(lines);

  const setLines = (next: Line[]) => {
    last.current = null;
    changeDraft({ lines: next });
  };
  const takeMaterial = (paste: Paste, { line, at }: Caret) => {
    const keys = hand.paste(paste, { line, at });
    last.current = { keys, lines };
    setFresh(keys);
  };
  const undo = () => {
    if (!last.current || !items.some(({ key }) => last.current?.keys.includes(key))) return false;
    last.current.keys.forEach(hand.remove);
    setLines([...last.current.lines]);
    return true;
  };
  /** Its text goes back to where the caret was. Every other line stays as it is. */
  const putBack = (item: Item) =>
    afterwards(hand.textOf(item), (text) => {
      const now = currentDraft().lines;
      const line = now.find(({ id }) => id === item.at?.line) ?? now.at(-1)!;
      const at = Math.min(item.at?.at ?? 0, line.text.length);
      const written = pasteInto(now, line.id, at, at, text)?.lines ?? write(now, line.id, line.text + text);
      setLines(written);
      changeDraft({ asText: true });
      hand.remove(item.key);
    });
  const useAsLines = (item: Item) =>
    afterwards(hand.textOf(item), (text) => {
      setLines(linesOf([requestOf(currentDraft().lines), text].filter(Boolean).join("\n")));
      hand.remove(item.key);
    });

  usePasteAnywhere(form);

  const start = (event?: FormEvent) => {
    event?.preventDefault();
    if (busy) return;
    // A blank keeps what was typed when the caret leaves it, which has to happen before sending.
    if (document.activeElement instanceof HTMLInputElement) {
      const field = document.activeElement;
      flushSync(() => field.blur());
    }
    const unfinished = form.current?.querySelector<HTMLElement>("[aria-invalid]");
    const now = currentDraft();
    const handed = itemsAt(NEW_JOB);
    const wrong = obstacle(now, handed);
    setProblem(unfinished ? null : wrong);
    if (unfinished) return unfinished.focus();
    if (countWritten(now.lines) === 0) form.current?.querySelector("textarea")?.focus();
    if (wrong) return;
    if (handed.some(isOnItsWay)) {
      setStarting(true);
      return void hand.arrived().then(() => {
        setStarting(false);
        start();
      });
    }
    if (now.plan) {
      afterwards(schedule.mutateAsync({ work: standingFrom(now, now.plan) }), ({ id }) => {
        clearDraft();
        void navigate({ to: "/standing", search: { work: id } });
      });
    } else {
      afterwards(create.mutateAsync(jobFrom(now, handed)), ({ id }) => {
        clearDraft();
        void navigate({ to: "/jobs/$id", params: { id } });
      });
    }
  };

  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- Ctrl and Enter start it from any field
    <form
      ref={form}
      className={styles.form}
      data-layout={layout}
      aria-label="New job"
      noValidate
      onSubmit={start}
      onKeyDown={(event) => {
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) start(event);
      }}
    >
      <Sheet className={styles.sheet} data-over={over || undefined} data-size={size}>
        {titled && <h2 className={styles.head}>New job</h2>}
        <BriefLines
          lines={lines}
          onChange={setLines}
          prompts={[promptFor(items), "Anything it must do, or must avoid?"]}
          size={size}
          forNewJob
          onFiles={hand.add}
          onMaterial={takeMaterial}
          onUndo={undo}
        />
        {words === "" && items.length === 0 && <p className="quiet small">One requirement on each line. A question gets a direct answer.</p>}
        <MaterialList items={items} hand={hand} words={words} lettered fresh={fresh} onPutBack={putBack} onUseAsLines={useAsLines} />
        <p>
          <AddFiles hand={hand} />
          {items.length === 0 && <span className="wide-only">, or paste or drop anything here</span>}
        </p>
        <OneOffer items={items} lines={lines} keptAsText={draft.asText} hand={hand} onLinesTaken={() => setLines(linesOf(""))} />
        <Terms me={me} people={people} items={items} typical={typical} />
        {plan && <PlanTerms heading={titled ? "h3" : "h2"} plan={plan} people={people} me={me} title={titleFrom(lines)} />}
        {(problem !== null || create.error || schedule.error) && (
          <div ref={intoView} className={styles.problem}>
            <Problem error={create.error ?? schedule.error ?? new Error(problem ?? "")} />
          </div>
        )}
        {waiting && <p role="status">{`It starts as soon as ${items.filter(isOnItsWay).length > 1 ? "all files have" : "the file has"} arrived.`}</p>}
        <div className={styles.start}>
          <Button type="submit" look="ink" busy={busy} className={styles.go} aria-keyshortcuts="Control+Enter">
            {plan ? (plan.trigger.kind === "once" ? "Schedule this job" : "Set up this work") : "Start"}
          </Button>
          <span className={styles.later}>
            {plan ? (
              <TextButton onClick={() => changeDraft({ plan: null })}>Start it now instead</TextButton>
            ) : layout === "docket" ? (
              <Link to="/new" search={{ repeat: true }}>
                Start later, or repeat
              </Link>
            ) : (
              <TextButton onClick={() => changeDraft({ plan: firstPlan() })}>Start later, or repeat</TextButton>
            )}
          </span>
        </div>
        <p className={styles.drop} aria-hidden="true">
          Drop to add
        </p>
      </Sheet>
    </form>
  );
}

/** On a phone the bar at the thumb would cover it. */
const intoView = (element: HTMLElement | null) => element?.scrollIntoView({ block: "nearest" });

/** What is pasted while no field has the caret goes to the first empty line, or the last one. */
function usePasteAnywhere(form: React.RefObject<HTMLFormElement | null>): void {
  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      if (event.target !== document.body || !event.clipboardData) return;
      const areas = [...(form.current?.querySelectorAll("textarea") ?? [])];
      const area = areas.find(({ value }) => value === "") ?? areas.at(-1);
      if (!area) return;
      event.preventDefault();
      area.focus();
      const again = new ClipboardEvent("paste", { clipboardData: event.clipboardData, bubbles: true, cancelable: true });
      // A paste made by a page changes nothing by itself, so one line is written here.
      if (area.dispatchEvent(again)) document.execCommand("insertText", false, event.clipboardData.getData("text/plain"));
    };
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
  }, [form]);
}

/** The usual terms in one sentence. Its blanks stand open once somebody wants another, and as long as one is. */
function Terms({ me, people, items, typical }: { me: Person | null; people: readonly Person[]; items: readonly Item[]; typical: TypicalCost | null }) {
  const draft = useDraft();
  const { plan, limits, model, reviewModel, viewers, approvers } = draft;
  const settings = useSettings().data;
  const models = useModels().data;
  const gateways = useGateways().data;
  const ended = useDesk().data?.finished.length;
  const [opened, setOpened] = useState(false);
  if (!settings || !models || !gateways) return null;
  const pictures = items.flatMap(({ key, file }) => (file && hasToBeSeen(file) ? [letterOf(key)] : []));
  const chosen = { settings, models, gateways, limits, model, onModel: (next: string | null) => changeDraft({ model: next }) };
  const differs = model !== null || reviewModel !== null || Object.keys(limits).length > 0 || viewers.length + approvers.length > 0;
  const repeats = plan !== null && plan.trigger.kind !== "once";
  return (
    <div className={styles.terms}>
      {opened || differs || !settings.default_model ? (
        <>
          <ModelTerms {...chosen} {...(!plan && { reviewModel, onReviewModel: (next: string | null) => changeDraft({ reviewModel: next }) })} />
          <LimitTerms settings={settings} value={limits} onChange={(next) => changeDraft({ limits: next })} repeats={repeats} />
          {!plan && othersOf(people, me).length > 0 && <PeopleTerms people={people} me={me} viewers={viewers} approvers={approvers} onChange={changeDraft} />}
          {typical && <p className="quiet small">{typicalWords(typical)}</p>}
        </>
      ) : (
        <UsualTerms settings={settings} models={models} isFirst={ended === 0} onChange={() => setOpened(true)} />
      )}
      {pictures.length > 0 && <CannotSee {...chosen} reviewModel={reviewModel} pictures={list(pictures)} />}
    </div>
  );
}

function PlanTerms({ heading: Heading, plan, people, me, title }: { heading: "h2" | "h3"; plan: Plan; people: readonly Person[]; me: Person | null; title: string }) {
  const change = (next: Partial<Plan>) => changeDraft((now) => ({ plan: { ...(now.plan ?? plan), ...next } }));
  return (
    <section aria-label="When it runs">
      <Heading className="visually-hidden">When it runs</Heading>
      <PlanSentence value={plan} onChange={change} people={people} me={me} />
      <Field label="Name in your lists">
        {(control) => <input {...control} value={plan.title} placeholder={title} onChange={(event) => change({ title: event.target.value })} />}
      </Field>
    </section>
  );
}

/** Half of the jobs cost less than the first figure, nine in ten less than the last. */
function typicalWords({ median_usd: median, high_usd: high }: TypicalCost): string {
  return `Jobs here usually cost about ${formatMoney(median)}. Few cost over ${formatMoney(high)}.`;
}

const EXAMPLES: Partial<Record<PasteKind, string>> = {
  code: "For example: find why it fails, and fix it.",
  trace: "For example: find the first cause.",
  log: "For example: find the first cause.",
  table: "For example: total the sales by region.",
};

/** The grey words on the first line follow from what was pasted. */
function promptFor(items: readonly Item[]): string {
  if (items.length === 0) return "What do you want to have, see or try out?";
  const { what } = items.find((item) => item.what === "code") ?? items.at(-1)!;
  return EXAMPLES[what ?? "text"] ?? "What should Dobby do with it?";
}

function obstacle({ lines, plan }: ReturnType<typeof currentDraft>, items: readonly Item[]): string | null {
  if (countWritten(lines) === 0) return items.length > 0 ? `Say what Dobby should do with ${letterOf(items[0]!.key)}.` : "Write what you want first.";
  const lost = missing(items);
  if (lost) return lost;
  if (!plan) return null;
  if (items.length > 0) return "Files cannot go with work that starts later yet. Remove them, or start it now.";
  return planProblem(plan, Date.now());
}

