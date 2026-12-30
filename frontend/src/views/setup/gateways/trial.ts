import type { Gateway, GatewayPreset, ModelInfo } from "@/api/contract";

export interface Step {
  works: boolean;
  words: string;
}

/** "The gateway accepted it. 14 models found." as steps. Nothing was tried when it can only be tried with a model. */
export function stepsOf(gateway: Pick<Gateway, "tested">): Step[] {
  return (gateway.tested ?? "")
    .split(/(?<=\.)\s+/)
    .filter(Boolean)
    .map((words) => ({ works: true, words }));
}

const EARLY = "The test ended early. ";

const tried = (value: boolean | null, yes: string, no: string): Step[] => (value === null ? [] : [{ works: value, words: value ? yes : no }]);

/** What came of asking a model a few small questions. */
export function trialOf(model: ModelInfo): Step[] {
  const notes = model.probe_notes ?? [];
  const early = notes.find((note) => note.startsWith(EARLY));
  const { tools, structured_output: forms } = model;
  const found = [
    ...tried(tools.value, "It used a tool when it was asked to. Jobs need that.", "It did not use a tool as it should. Dobby explains tools to it in words, which is less reliable."),
    ...tried(forms.value, "It filled in a small form.", "It fills in forms only with help."),
  ];
  if (early !== undefined) {
    // What is known of its tools may be the gateway's word, and not a finding of this test.
    const seen = tools.provenance === "probe" ? [{ works: true, words: `${model.name} answered a small question.` }, ...found] : [];
    return [...seen, { works: false, words: early.slice(EARLY.length) }];
  }
  return [{ works: true, words: `${model.name} answered a small question.` }, ...found];
}

export const didAnswer = (steps: readonly Step[]): boolean => steps[0]?.works === true;

/** Whether a person has to name its models: it lists none, or says only which could be had. */
export function wantsNames(gateway: Gateway, preset: GatewayPreset | undefined): boolean {
  if (gateway.is_demo || gateway.status !== "ok") return false;
  // The server's remark says it of a gateway that turned out to have no list, also once a model was added.
  return preset?.lists_models === false || gateway.model_count === 0 || /lists no models/.test(gateway.status_detail ?? "");
}
