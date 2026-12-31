import type { Values } from './state.ts';

const CONDITION = /^(?<not>!?)(?<name>[^\s!=<>]+)(?:=(?<is>.*))?$/;

function conditions(rule: string): { not: boolean; name: string; is: string | undefined }[] {
  return rule.trim().split(/\s+/).map((each) => {
    const { not, name, is } = CONDITION.exec(each)?.groups ?? {};
    if (!name) throw new Error(`“${rule}” is not a rule such as "late", "!late" or "best=a"`);
    return { not: not === '!', name, is };
  });
}

/** Whether every condition of `data-when` holds: "x", "!x", "x=a", "!x=a". */
export const holds = (rule: string, values: Values): boolean =>
  conditions(rule).every(({ not, name, is }) =>
    (is === undefined ? Boolean(values[name]) : String(values[name]) === is) !== not);

/** The values that a rule speaks of and that nothing gives, mostly a slip of the pen. */
export const unknownIn = (rule: string, values: Values): string[] =>
  conditions(rule).flatMap(({ name }) => (name in values ? [] : [name]));
