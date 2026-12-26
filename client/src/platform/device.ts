import type { Schemas } from '@anthology/api-types';

type System = 'Android' | 'iOS' | 'macOS' | 'Windows' | 'Linux';

function systemOf(agent: string): System | '' {
  return /Android/.test(agent)
    ? 'Android'
    : /iPhone|iPad/.test(agent)
      ? 'iOS'
      : /Mac OS X/.test(agent)
        ? 'macOS'
        : /Windows/.test(agent)
          ? 'Windows'
          : /Linux/.test(agent)
            ? 'Linux'
            : '';
}

/**
 * The system the packages of the apps are chosen for; null if it is not recognised, as for an
 * iPad that calls itself a Mac.
 */
export function detectSystem(): System | null {
  const agent = globalThis.navigator?.userAgent ?? '';
  const system = systemOf(agent);
  // No Mac has a touch screen.
  if (system === 'macOS' && (globalThis.navigator?.maxTouchPoints ?? 0) > 1) return null;
  return system || null;
}

/** Describes this client installation for device registration on sign-in. */
export function describeDevice(): Omit<Schemas['DeviceIn'], 'id'> {
  const agent = globalThis.navigator?.userAgent ?? '';
  const browser = /Firefox\//.test(agent)
    ? 'Firefox'
    : /Edg\//.test(agent)
      ? 'Edge'
      : /Chrome\//.test(agent)
        ? 'Chrome'
        : /Safari\//.test(agent)
          ? 'Safari'
          : 'Browser';
  const system = systemOf(agent);
  return {
    name: system ? `${browser} · ${system}` : browser,
    type: 'web',
    platform: agent.slice(0, 128),
  };
}
