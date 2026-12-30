import { useSession } from "@/api/session";

/** What the signed-in person may do here. The server holds the same rules. */
export function useRights() {
  const role = useSession().data?.person?.role;
  return {
    /** Tell Dobby what to keep. */
    takesPart: role !== undefined && role !== "viewer",
    /** Decide what everybody's jobs go by. */
    owns: role === "owner",
  };
}
