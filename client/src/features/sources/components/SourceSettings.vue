<template>
  <section class="settings-section" aria-labelledby="source-settings-title">
    <h2 id="source-settings-title" class="settings-section__title">
      {{ t('sources.settings.title') }}
    </h2>
    <p class="text-muted">{{ t('sources.settings.hint') }}</p>
    <p v-if="!all.length" class="text-muted">{{ t('sources.status.none') }}</p>
    <article
      v-for="service in all"
      :key="service.id"
      class="source-settings__service"
      :data-testid="`source-settings-${service.id}`"
    >
      <header class="source-settings__header">
        <span class="source-settings__name">{{ service.name }}</span>
        <span v-if="service.version" class="mono text-muted">{{ service.version }}</span>
        <span>
          {{
            service.available
              ? t('sources.status.available')
              : t(`sources.problems.${service.problem ?? 'unreachable'}`)
          }}
        </span>
        <span v-if="service.login_required" class="text-muted">
          {{ service.logged_in ? t('sources.settings.loggedIn') : t('sources.settings.loggedOut') }}
        </span>
      </header>
      <DeviceLogin
        v-if="service.login_method === 'device' && service.problem !== 'incompatible'"
        :service="service.id"
        :logged-in="service.logged_in === true"
        :logout-pending="logins[service.id]?.logout_pending ?? false"
        @start="delete messages[service.id]"
        @refused="load(service.id)"
      />
      <form
        v-else-if="hasForm(service)"
        class="source-settings__login"
        @submit.prevent="save(service.id)"
      >
        <template v-for="field in logins[service.id]!.fields" :key="field.name">
          <!-- Stored values are never shown: a fixed mask says that nothing is missing. -->
          <q-input
            v-if="!editing[service.id] && isStored(service.id, field.name)"
            :model-value="MASK"
            dense
            outlined
            readonly
            type="password"
            :label="field.label"
            :hint="t('sources.settings.storedField')"
            :data-testid="`login-${service.id}-${field.name}`"
          />
          <q-input
            v-else
            v-model="values[service.id]![field.name]"
            dense
            outlined
            autocomplete="off"
            :type="field.secret ? 'password' : 'text'"
            :label="field.label"
            :placeholder="
              isStored(service.id, field.name) ? t('sources.settings.keepPlaceholder') : ''
            "
            :data-testid="`login-${service.id}-${field.name}`"
          />
        </template>
        <q-btn
          v-if="editing[service.id] || !complete(service.id)"
          type="submit"
          unelevated
          no-caps
          color="primary"
          :label="t('sources.settings.save')"
          :data-testid="`login-save-${service.id}`"
        />
        <q-btn
          v-else
          flat
          no-caps
          :label="t('sources.settings.change')"
          :data-testid="`login-change-${service.id}`"
          @click="editing[service.id] = true"
        />
      </form>
      <q-btn
        v-if="canLogOut(service)"
        flat
        no-caps
        :label="t('sources.settings.logout')"
        :data-testid="`logout-${service.id}`"
        @click="logout(service.id)"
      />
      <p v-if="message(service.id)" role="status" :data-testid="`login-message-${service.id}`">
        {{ t(`sources.settings.${message(service.id)}`) }}
      </p>
    </article>
  </section>
</template>

<script setup lang="ts">
import type { Schemas, SourceServiceRow } from '@anthology/api-types';
import { reactive, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import { useSourceServices } from '../services';
import DeviceLogin from './DeviceLogin.vue';

/** Source services for admins with the login form (spec: sources, Source service login). */
const { t } = useI18n();
const { all } = useSourceServices();
const logins = reactive<Record<string, Schemas['LoginOut']>>({});
const values = reactive<Record<string, Record<string, string>>>({});
const LOGOUT_MESSAGES = [
  'loggedOutNow',
  'logoutPending',
  'sessionMayExist',
  'logoutFailed',
] as const;
type Message =
  (typeof LOGOUT_MESSAGES)[number] | 'saved' | 'failed' | 'busy' | 'oldSession' | 'incompatible';
const messages = reactive<Record<string, Message>>({});
const editing = reactive<Record<string, boolean>>({});
const MASK = '••••••••';

const isStored = (id: string, name: string) => logins[id]?.stored_fields.includes(name) ?? false;
const complete = (id: string) =>
  logins[id]?.fields.every((field) => isStored(id, field.name)) ?? false;

// The login of every service that needs one, so stored fields show masked at once.
watch(
  () => all.value.filter((service) => service.login_required).map((service) => service.id),
  (ids) => {
    for (const id of ids) if (!(id in logins)) void load(id);
  },
  { immediate: true },
);

// Only logins made of fields have a form (null: not checked since the server knows methods).
const hasForm = (service: SourceServiceRow) =>
  (service.login_method === 'fields' || service.login_method === null) &&
  !!logins[service.id]?.fields.length;

// An outstanding logout is said also after a reload.
const message = (id: string): Message | undefined =>
  messages[id] ?? (logins[id]?.logout_pending ? 'logoutPending' : undefined);

function clearLogoutMessage(id: string): void {
  if ((LOGOUT_MESSAGES as readonly string[]).includes(messages[id] ?? '')) delete messages[id];
}

// A service that becomes logged in makes an earlier logout message wrong.
watch(
  () =>
    all.value
      .filter((service) => service.logged_in === true)
      .map((service) => service.id)
      .join(' '),
  (now, before) => {
    const known = new Set(before.split(' '));
    now.split(' ').forEach((id) => known.has(id) || clearLogoutMessage(id));
  },
);

// The server changes the row when an outstanding logout gets through.
watch(
  () => all.value.map((service) => `${service.id} ${service.checked_at}`),
  () => {
    for (const { id } of all.value) if (logins[id]?.logout_pending) void load(id);
  },
);

// An unreachable service may still have a session (`logged_in` is unknown then).
const canLogOut = (service: SourceServiceRow) =>
  service.login_method === 'device'
    ? service.logged_in !== false
    : service.login_required && (service.logged_in === true || !!logins[service.id]?.stored);

const params = (id: string) => ({ params: { path: { service_id: id } } });

async function load(id: string): Promise<void> {
  const { data } = await getServices().api.GET(
    '/api/v1/sources/services/{service_id}/login',
    params(id),
  );
  if (!data) return;
  if (logins[id]?.logout_pending && !data.logout_pending && messages[id] === 'logoutPending') {
    delete messages[id];
  }
  values[id] ??= {};
  for (const field of data.fields) values[id][field.name] ??= '';
  logins[id] = data;
}

/** Why the server refused a login: an outstanding logout it could not get through (502), a
 * login or logout in progress or an incompatible service (409). */
function refusal(status: number | undefined, detail: unknown): Message {
  if (status === 502) return 'oldSession';
  if (status === 409) return detail === 'incompatible' ? 'incompatible' : 'busy';
  return 'failed';
}

async function save(id: string): Promise<void> {
  delete messages[id];
  const { data, error, response } = await getServices()
    .api.PUT('/api/v1/sources/services/{service_id}/login', {
      ...params(id),
      body: { fields: { ...values[id] } },
    })
    .catch(() => ({ data: undefined, error: undefined, response: undefined }));
  // The values are not kept in the page once they are stored.
  values[id] = Object.fromEntries(Object.keys(values[id] ?? {}).map((name) => [name, '']));
  editing[id] = false;
  if (data) {
    logins[id] = data;
    messages[id] = data.logged_in ? 'saved' : 'failed';
  } else {
    messages[id] = refusal(response?.status, (error as { detail?: unknown } | undefined)?.detail);
    await load(id);
  }
}

async function logout(id: string): Promise<void> {
  const { data } = await getServices()
    .api.DELETE('/api/v1/sources/services/{service_id}/login', params(id))
    .catch(() => ({ data: undefined }));
  if (!data) {
    messages[id] = 'logoutFailed';
    return;
  }
  editing[id] = false;
  const answers = {
    ended: 'loggedOutNow',
    pending: 'logoutPending',
    may_exist: 'sessionMayExist',
  } as const;
  messages[id] = answers[data.session];
  await load(id);
}
</script>

<style scoped>
.source-settings__service {
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--color-divider);
}

.source-settings__header {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-3);
}

.source-settings__name {
  font-weight: var(--weight-medium);
}

.source-settings__login {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-2);
}
</style>
