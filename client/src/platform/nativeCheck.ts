/** Checking a server in an installed app: the native part asks, the web engine confirms. */
import type { ServerCheck } from './platform';

/** How long the web engine may take to confirm what the native part found. */
const CHECK_TIMEOUT_MS = 10_000;

/** The web engine has to reach the server too: the interface uses it, and may judge a
 * certificate differently than the native part. */
export async function confirmByWebEngine(checked: ServerCheck): Promise<ServerCheck> {
  if (checked.outcome !== 'ok') return checked;
  const reached = await fetch(`${checked.url}/api/v1/health`, {
    signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
  }).then(
    (response) => response.ok,
    () => false,
  );
  return reached ? checked : { ...checked, outcome: 'blocked' };
}
