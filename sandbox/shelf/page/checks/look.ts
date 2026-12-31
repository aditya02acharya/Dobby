// What a look at the page would find, at this width and with these values. Nobody pays for it but
// whoever asks for `dobby.faults`.
import { part } from '../faults.ts';
import { onPhone } from '../phone.ts';
import { foreignFonts } from './fonts.ts';
import { goalsOutside } from './maps.ts';
import { leftAlone } from './printed.ts';
import { smallWords } from './small.ts';
import { struckWords } from './struck.ts';

export function look(): string[] {
  const checks = [goalsOutside, struckWords, foreignFonts, onPhone() ? smallWords : leftAlone];
  return checks.flatMap((check) => part('look', check) ?? []);
}
