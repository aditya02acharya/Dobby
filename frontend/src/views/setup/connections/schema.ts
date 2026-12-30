export interface Parameter {
  name: string;
  /** "text", "a list of dates", "one of low, high" */
  kind: string;
  required: boolean;
  description: string;
}

type Schema = Record<string, unknown>;

const isSchema = (value: unknown): value is Schema => typeof value === "object" && value !== null && !Array.isArray(value);

const KINDS: Record<string, string> = {
  string: "text",
  number: "a number",
  integer: "a whole number",
  boolean: "yes or no",
  object: "a set of values",
  null: "nothing",
};

const MANY: Record<string, string> = {
  text: "texts",
  "a number": "numbers",
  "a whole number": "whole numbers",
  "a set of values": "sets of values",
  "a date": "dates",
  "a date and time": "dates and times",
};

/** What a tool takes, from its JSON Schema. Anything unusual is still listed, only with fewer words. */
export function parametersOf(schema: Schema): Parameter[] {
  const properties = isSchema(schema["properties"]) ? schema["properties"] : {};
  const required = Array.isArray(schema["required"]) ? schema["required"] : [];
  return Object.entries(properties).map(([name, value]) => {
    const property = isSchema(value) ? value : {};
    return {
      name,
      kind: kindOf(property),
      required: required.includes(name),
      description: typeof property["description"] === "string" ? property["description"] : "",
    };
  });
}

function kindOf(property: Schema): string {
  if (Array.isArray(property["enum"])) return `one of ${property["enum"].map(String).join(", ")}`;
  const type = property["type"];
  if (type === "array") return listOf(property["items"]);
  if (property["format"] === "date") return "a date";
  if (property["format"] === "date-time") return "a date and time";
  return typeof type === "string" ? (KINDS[type] ?? type) : "any value";
}

function listOf(items: unknown): string {
  if (!isSchema(items)) return "a list";
  const each = kindOf(items);
  return MANY[each] ? `a list of ${MANY[each]}` : `a list, each ${each}`;
}

export interface ParameterChange {
  name: string;
  before: string;
  after: string;
}

const inWords = (each: Parameter | undefined): string =>
  each ? [each.kind + (each.required ? "" : " (optional)"), each.description].filter(Boolean).join(". ") : "";

/**
 * How what a tool is given differs between two of its definitions, one parameter at a time. Empty when
 * the difference is somewhere that this reading leaves out: the texts themselves have to be shown then.
 */
export function parameterChanges(before: string, after: string): ParameterChange[] {
  const [old, now] = [before, after].map((text) => {
    try {
      const schema: unknown = JSON.parse(text);
      return isSchema(schema) ? parametersOf(schema) : [];
    } catch {
      return [];
    }
  }) as [Parameter[], Parameter[]];
  const names = [...new Set([...now, ...old].map((each) => each.name))];
  return names
    .map((name) => ({ name, before: inWords(old.find((each) => each.name === name)), after: inWords(now.find((each) => each.name === name)) }))
    .filter((change) => change.before !== change.after);
}
