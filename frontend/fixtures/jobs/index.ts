import type { JobFixture } from "../build.ts";
import { depot } from "./depot.ts";
import { blocked, cancelled, lease, partial, slides, website } from "./finished.ts";
import { longReport } from "./long.ts";
import { fares } from "./material.ts";
import { boardDeck, lesson, offer, permits, repair } from "./results.ts";
import { flat } from "./flat.ts";
import { roof } from "./roof.ts";
import { chargers, seasonTickets } from "./rounds.ts";
import { runs } from "./runs.ts";
import { letters, stocktake, unconfirmed } from "./waiting.ts";
import { handbook, paused, queued, survey } from "./working.ts";

/** Newest first, as the API lists them. frontend/README.md says what each one shows. */
export const jobs: readonly JobFixture[] = [
  queued,
  survey,
  paused,
  lease,
  depot,
  stocktake,
  unconfirmed,
  partial,
  handbook,
  letters,
  blocked,
  slides,
  ...runs,
  cancelled,
  website,
  longReport,
  fares,
  chargers,
  repair,
  lesson,
  boardDeck,
  offer,
  permits,
  roof,
  flat,
  seasonTickets,
];
