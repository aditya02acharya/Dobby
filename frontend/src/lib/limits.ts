import type { EffectiveLimits, JobDetail, Limits, OrganisationPolicy, Permission, Verb } from "@/api/contract";
import { list, verbWords } from "./words";

/** Who set a limit: "Set by line 4" when it came from the brief, or "Your default". */
export function setBy(field: keyof Limits, { limits, brief }: Pick<JobDetail, "limits" | "brief">): string {
  const source = limits.sources.find((each) => each.field === field);
  switch (source?.layer) {
    case "organisation":
      return "Set by your organisation";
    case "job":
      return "Set for this job";
    case "brief": {
      const line = brief.clauses.find((clause) => clause.id === source.clause_id);
      return line ? `Set by line ${line.number}` : "Set by the brief";
    }
    default:
      return "Your default";
  }
}

export function isDefault(field: keyof Limits, limits: EffectiveLimits): boolean {
  const layer = limits.sources.find((each) => each.field === field)?.layer;
  return layer === undefined || layer === "default";
}

export const VERBS: readonly Verb[] = ["inspect", "draft", "change", "share", "publish", "spend"];

const FREEDOM: Record<Permission, number> = { deny: 0, ask: 1, allow: 2 };

/** The narrower of the two, which is what counts. */
export function narrower(one: Permission, other: Permission): Permission {
  return FREEDOM[one] <= FREEDOM[other] ? one : other;
}

export type Permissions = Record<Verb, Permission>;

/** What nobody has settled: reading and drafting have no effect outside, and anything else is asked about. */
const UNSAID: Permissions = { inspect: "allow", draft: "allow", change: "ask", share: "ask", publish: "ask", spend: "ask" };

/** The most that any job may do. */
export const mostAllowed = (organisation: Pick<OrganisationPolicy, "permissions">): Permissions => ({ ...UNSAID, ...organisation.permissions });

/** What a new job may do before anybody says more. The defaults can only narrow, and may be silent. */
export function usuallyAllowed(organisation: Pick<OrganisationPolicy, "permissions">, defaults: Pick<Limits, "permissions">): Permissions {
  const most = mostAllowed(organisation);
  return Object.fromEntries(VERBS.map((verb) => [verb, narrower(defaults.permissions[verb] ?? most[verb], most[verb])])) as Permissions;
}

/** Where the permission for one kind of effect comes from, when it is this job's own. */
export function permissionSetBy(verb: Verb, { limits, brief }: Pick<JobDetail, "limits" | "brief">): string | null {
  const source = limits.sources.find((each) => each.field === `permissions.${verb}`);
  if (source?.layer === "job") return "Set for this job";
  if (source?.layer !== "brief") return null;
  const line = brief.clauses.find((clause) => clause.id === source.clause_id);
  return line ? `Set by line ${line.number}` : "Set by the brief";
}

function verbsWith(permission: Permission, permissions: Limits["permissions"]): string[] {
  return VERBS.filter((verb) => (permissions[verb] ?? "ask") === permission).map((verb) => verbWords[verb]);
}

/** "read, draft or change", or nothing. */
export const verbList = (permission: Permission, permissions: Limits["permissions"]): string =>
  list(verbsWith(permission, permissions), "or");

/** "your files and the web", "only the files you supplied" or "only gov.uk and example.org". */
export function sourceRuleWords({ source_mode: mode, allowed_domains: allowed }: Pick<Limits, "source_mode" | "allowed_domains">): string {
  if (mode === "supplied_only") return "only the files you supply";
  return allowed.length > 0 ? `your files and ${list(allowed)}` : "your files and the web";
}
