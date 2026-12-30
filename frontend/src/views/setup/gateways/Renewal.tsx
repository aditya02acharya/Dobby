import type { Gateway } from "@/api/contract";
import { When } from "@/components/When";

/** How Dobby signs in, without anything secret. */
export function signInWords({ sign_in: signIn, key_hint: hint }: Gateway): string {
  switch (signIn.method) {
    case "none":
      return "No key";
    case "key":
      return hint ? `Key ends in ${hint}` : "Key stored";
    case "aws":
      return `AWS access key ${signIn.access_key_id}`;
    case "google":
      return `Service account ${signIn.account}`;
    case "entra":
      return signIn.uses_certificate ? "Microsoft Entra ID, with a certificate" : "Microsoft Entra ID";
    case "oauth":
      return "Tokens from an OAuth server";
  }
}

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
