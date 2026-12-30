import type { Claim, Source } from "@/api/contract";

/** The answer as plain words, with the sources it rests on below, so that it can be checked wherever it is pasted. */
export function withSources(text: string, claims: readonly Claim[], sources: readonly Source[]): string {
  const words = text.replaceAll(/\[\^c\d+\]/g, "").replaceAll(/\*\*|__/g, "").trim();
  const lines = new Set(
    claims.flatMap((claim) =>
      claim.evidence.flatMap((passage) => {
        const source = sources.find((each) => each.id === passage.source_id);
        return source ? [[source.title, passage.locator, source.url].filter(Boolean).join(", ")] : [];
      }),
    ),
  );
  return lines.size === 0 ? words : `${words}\n\nSource: ${[...lines].join("\nSource: ")}`;
}
