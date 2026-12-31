<template>
  <!-- Both stay when the route changes: right after a start, the app is still on its way to the
       first page, which would close them unseen. -->
  <q-dialog
    :model-value="link !== null"
    :persistent="busy || interrupted"
    no-route-dismiss
    @update:model-value="close"
  >
    <q-card class="connect-dialog" data-testid="connect-dialog">
      <q-card-section>
        <h2 class="connect-dialog__title">
          {{ t(already ? 'connect.already.title' : 'connect.title') }}
        </h2>
        <p v-if="redirected && !already" role="alert" data-testid="connect-redirected">
          {{ t('connect.redirected') }}
        </p>
        <p v-else-if="!already">{{ t('connect.intro') }}</p>
        <p class="connect-dialog__address" data-testid="connect-server">{{ target }}</p>
        <p v-if="already" data-testid="connect-already">{{ t('connect.already.text') }}</p>
        <template v-else>
          <p v-if="leaving" data-testid="connect-leaving">
            {{ t('connect.leaving', { url: leaving }) }}
          </p>
          <OfflineLoss v-if="leaving && losing" :loss="losing" />
          <p v-if="insecure" class="connect-dialog__warning" role="alert">
            <q-icon name="lock_open" aria-hidden="true" />
            <span data-testid="connect-insecure">{{ t('connect.insecure') }}</span>
          </p>
          <p>{{ t('connect.onlyOwn') }}</p>
        </template>
        <LocalNetworkNotice v-if="network" @allowed="allowed" />
        <p v-if="problem" class="form-error" role="alert" data-testid="connect-problem">
          <q-icon name="error_outline" aria-hidden="true" /> {{ t(problem) }}
        </p>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          autofocus
          data-autofocus
          :label="t(problem || already ? 'connect.close' : 'connect.cancel')"
          :disable="busy"
          data-testid="connect-cancel"
          @click="close"
        />
        <q-btn
          v-if="!problem && !already"
          outline
          no-caps
          :label="t('connect.confirm')"
          :loading="busy"
          data-testid="connect-confirm"
          @click="confirm"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>

  <q-dialog
    :model-value="signedInAs !== null"
    no-route-dismiss
    @update:model-value="signedInAs = null"
  >
    <q-card class="connect-dialog" data-testid="connect-done">
      <q-card-section>
        <p role="status">{{ t('connect.signedInAs', { name: signedInAs }) }}</p>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          data-testid="connect-done-close"
          :label="t('connect.close')"
          @click="signedInAs = null"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { useAuthStore } from '@/features/users/store';
import { platform } from '@/platform/platform';

import OfflineLoss from '@/features/offline/components/OfflineLoss.vue';
import { type Loss, offlineLoss } from '@/features/offline/loss';

import { CONNECTED_MARKER, RedeemError, redeemCode, takeOver, UntouchedError } from '../connect';
import LocalNetworkNotice from './LocalNetworkNotice.vue';

/**
 * A link that asks to connect the app: any website can open one, so nothing is contacted
 * before the user confirms the server's address, and "Cancel" is the default.
 */
const { t } = useI18n();
const auth = useAuthStore();
const app = platform();
const control = app.server!;

const link = shallowRef<{ server: string; code: string } | null>(null);
/** The address that is shown and contacted: the link's, or where that one redirects to. */
const target = ref('');
const redirected = ref(false);
const already = ref(false);
const busy = ref(false);
const problem = ref<string | null>(null);
/** The server lies in the local network, which the app may not reach yet. */
const network = ref(false);
/** The change stopped halfway: the interface has to start afresh. */
const interrupted = ref(false);
/** What leaving the current server removes from this computer. */
const losing = ref<Loss | null>(null);
const signedInAs = ref<string | null>(null);

const insecure = computed(() => target.value.startsWith('http:'));
const leaving = computed(() => {
  const current = link.value && control.current();
  return current && current.url !== target.value ? current.url : null;
});

/** Whether the app belongs to this server and is signed in there. */
async function signedInTo(url: string): Promise<boolean> {
  if (control.current()?.url !== url) return false;
  await auth.restore().catch(() => undefined);
  return auth.signedIn;
}

let taking = false;

/** Set while it is being found out what a change of the server removes. */
let measuring: Promise<void> | null = null;

function measure(): void {
  losing.value = null;
  measuring = null;
  const current = control.current();
  if (!current || current.url === target.value) return;
  measuring = offlineLoss().then((found) => {
    losing.value = found;
    measuring = null;
  });
}

/** One link at a time: an open question is never exchanged under the user's hand. */
async function take(): Promise<void> {
  if (link.value || taking) return;
  taking = true;
  try {
    const next = await app.appLink!.take().catch(() => null);
    if (!next) return;
    const signedIn = await signedInTo(next.server);
    target.value = next.server;
    redirected.value = false;
    problem.value = null;
    network.value = false;
    already.value = signedIn;
    // The code of an app that is signed in here already is not kept.
    link.value = signedIn ? { server: next.server, code: '' } : next;
    measure();
  } finally {
    taking = false;
  }
}

async function confirm(): Promise<void> {
  const asked = link.value;
  if (!asked || busy.value) return;
  busy.value = true;
  try {
    if (measuring) {
      // Confirmed before it was said what goes: say it, and ask again.
      await measuring;
      if (losing.value) return;
    }
    const url = target.value;
    const checked = await control.check(url).catch(() => null);
    network.value = checked?.outcome === 'local_network';
    if (network.value) return;
    if (!checked || checked.outcome !== 'ok' || !checked.url) {
      const outcome = checked && checked.outcome !== 'ok' ? checked.outcome : 'unreachable';
      problem.value = `server.outcomes.${outcome}`;
      return;
    }
    if (checked.url !== url) {
      // Another address than the confirmed one: ask again before the code goes there.
      already.value = await signedInTo(checked.url);
      target.value = checked.url;
      redirected.value = true;
      return;
    }
    const current = control.current();
    const deviceId = current?.url === url ? current.deviceId : null;
    const tokens = await redeemCode(url, asked.code, deviceId);
    await takeOver({ url, insecureConfirmed: !checked.encrypted }, tokens);
  } catch (error) {
    if (error instanceof RedeemError) {
      problem.value = error.reason === 'expired' ? 'connect.expired' : 'connect.failed';
    } else if (error instanceof UntouchedError) {
      problem.value = 'server.saveFailed';
    } else {
      interrupted.value = true;
      problem.value = 'server.changeFailed';
    }
  } finally {
    busy.value = false;
  }
}

/** The permission is there now: go on with what was confirmed. */
function allowed(): void {
  network.value = false;
  void confirm();
}

function close(): void {
  if (busy.value) return;
  link.value = null;
  if (interrupted.value) app.reload();
  else void take();
}

/** After the reload: a foreign link could have signed the app in to another account. */
watch(
  () => auth.user,
  (user) => {
    if (!user || !sessionStorage.getItem(CONNECTED_MARKER)) return;
    sessionStorage.removeItem(CONNECTED_MARKER);
    signedInAs.value = user.display_name;
  },
  { immediate: true },
);

onMounted(async () => {
  await app.appLink!.listen(() => void take());
  await take();
});
</script>

<style scoped>
.connect-dialog {
  max-width: 32rem;
}

.connect-dialog__title {
  margin: 0 0 var(--space-3);
  font-size: var(--text-lg);
  font-weight: var(--weight-bold);
}

.connect-dialog__address {
  font-family: var(--font-mono);
  overflow-wrap: anywhere;
}

.connect-dialog__warning {
  color: var(--color-status-warning);
}
</style>
