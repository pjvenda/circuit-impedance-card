import { version } from "../package.json";

/** The card's own number, without the commit */
export const CARD_VERSION: string = version;

export interface VersionText {
  text: string;
  /** What to do when the two do not belong together */
  problem?: string;
}

/** Test builds add their commit, such as 0.1.0-0ab32c1. Only the number is compared. */
const numbers = (version: string) => version.split("-")[0]!.split(".").map(Number);

const RESTART = "Home Assistant still runs an older version of the integration than this card. Restart Home Assistant";
const RESET =
  "This device still shows an older card than the integration. Reload the page without its cache (Ctrl+F5). In the " +
  "Android app, choose Settings > Companion app > Troubleshooting > Reset frontend cache, then close the app fully " +
  "and open it again. In the iPhone app, look under Debugging instead";

/**
 * The card and the integration are installed together, so their numbers differ
 * only when a browser kept an old card, or Home Assistant was not restarted.
 * Integrations before 0.0.5 do not send theirs.
 */
export function versionText(integration: string | undefined, card = CARD_VERSION): VersionText {
  if (!integration) return { text: `Card ${card} · Integration before 0.0.5`, problem: RESTART };
  const text = `Card ${card} · Integration ${integration}`;
  const [ours, theirs] = [numbers(card), numbers(integration)];
  const at = ours.findIndex((n, i) => n !== theirs[i]);
  if (at < 0) return { text };
  return { text, problem: ours[at]! > (theirs[at] ?? 0) ? RESTART : RESET };
}
