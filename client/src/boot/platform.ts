import { defineBoot } from '#q-app';

import { loadPlatform } from '@/platform/platform';

export default defineBoot(() => loadPlatform());
