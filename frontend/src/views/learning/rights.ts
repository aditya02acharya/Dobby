import { useSession } from "@/api/session";

/** What the signed-in person may do here. The server holds the same rules. */
export function useRights() {
  const role = useSession().data?.person?.role;
  return {
    /** Tell Dobby something, and have a lesson tried. */
    takesPart: role !== undefined && role !== "viewer",
    /** Settle what everybody's jobs go by. */
    decides: role === "owner" || role === "approver",
    owns: role === "owner",
  };
}
