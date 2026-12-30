import type { Gateway } from "@/api/contract";
import { When } from "@/components/When";

/** When Dobby last got a token, and whether it worked. Tokens end within the hour, so this has to go on by itself. */
export function Renewal({ gateway: { sign_in: signIn }, brief = false }: { gateway: Gateway; brief?: boolean }) {
  if (!signIn.renews) return null;
  if (!signIn.renewed_at || signIn.renewal_works === null) return <>Dobby has not asked for a token yet.</>;
  if (signIn.renewal_works) {
    return (
      <>
        Last token <When at={signIn.renewed_at} as="afterVerb" />, valid for {signIn.valid_minutes} minutes. Dobby gets the next one before it ends.
      </>
    );
  }
  return (
    <>
      <strong>No new token <When at={signIn.renewed_at} as="afterVerb" />.</strong>
      {/* Beside a gateway that failed for this very reason, it has been said. */}
      {!brief && ` ${signIn.detail}`}
    </>
  );
}
