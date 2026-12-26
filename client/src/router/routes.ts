import type { RouteRecordRaw } from 'vue-router';

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    children: [
      { path: '', redirect: { name: 'local' } },
      {
        path: 'streaming',
        name: 'streaming',
        component: () => import('@/pages/StreamingPage.vue'),
      },
      {
        // Local view: the library (spec: library, Local library view and following).
        path: 'local',
        name: 'local',
        component: () => import('@/pages/LocalPage.vue'),
        redirect: { name: 'library-albums' },
        children: [
          {
            path: 'albums',
            name: 'library-albums',
            component: () => import('@/features/library/pages/AlbumsPage.vue'),
          },
          {
            path: 'artists',
            name: 'library-artists',
            component: () => import('@/features/library/pages/ArtistsPage.vue'),
          },
          {
            path: 'artists/:artistId',
            name: 'library-artist',
            props: true,
            component: () => import('@/features/library/pages/ArtistPage.vue'),
          },
          {
            path: 'releases/:releaseId',
            name: 'library-release',
            props: true,
            component: () => import('@/features/library/pages/ReleasePage.vue'),
          },
          {
            path: 'tracks',
            name: 'library-tracks',
            component: () => import('@/features/library/pages/TracksPage.vue'),
          },
          {
            // Personal data (spec: personal-data): playlists, favorites, history.
            path: 'playlists',
            name: 'playlists',
            component: () => import('@/features/personal-data/pages/PlaylistsPage.vue'),
          },
          {
            path: 'playlists/:playlistId',
            name: 'playlist',
            props: true,
            component: () => import('@/features/personal-data/pages/PlaylistPage.vue'),
          },
          {
            path: 'favorites',
            name: 'favorites',
            component: () => import('@/features/personal-data/pages/FavoritesPage.vue'),
          },
          {
            path: 'history',
            name: 'history',
            component: () => import('@/features/personal-data/pages/HistoryPage.vue'),
          },
          {
            // Search (spec: search): text, type and context in the query.
            path: 'search',
            name: 'search',
            component: () => import('@/features/search/pages/SearchPage.vue'),
          },
        ],
      },
      {
        // Works (spec: works): list, persons, a person and a work.
        path: 'works',
        component: () => import('@/pages/WorksPage.vue'),
        children: [
          {
            path: '',
            name: 'works',
            component: () => import('@/features/works/pages/WorksListPage.vue'),
          },
          {
            path: 'persons',
            name: 'persons',
            component: () => import('@/features/works/pages/PersonsPage.vue'),
          },
          {
            path: 'persons/:personId',
            name: 'person',
            props: true,
            component: () => import('@/features/works/pages/PersonPage.vue'),
          },
          {
            path: ':workId',
            name: 'work',
            props: true,
            component: () => import('@/features/works/pages/WorkPage.vue'),
          },
        ],
      },
      {
        // Review list (spec: review): editors and admins.
        path: 'review',
        name: 'review',
        meta: { editors: true },
        component: () => import('@/features/review/pages/ReviewPage.vue'),
      },
      {
        // Conflict list (spec: tagging, Conflict list): editors and admins.
        path: 'conflicts',
        name: 'conflicts',
        meta: { editors: true },
        component: () => import('@/features/tagging/pages/ConflictsPage.vue'),
      },
      {
        // Offline content (spec: offline): installed apps only.
        path: 'offline',
        name: 'offline',
        component: () => import('@/features/offline/pages/OfflinePage.vue'),
      },
      { path: 'settings', name: 'settings', component: () => import('@/pages/SettingsPage.vue') },
      // Developer demo of a large list (server needs ANTHOLOGY_DEV_DEMO=true); dev builds only.
      ...(import.meta.env.DEV
        ? [
            {
              path: 'dev/demo',
              name: 'demo',
              component: () => import('@/features/dev/DemoListPage.vue'),
            },
          ]
        : []),
    ],
  },
  {
    path: '/',
    component: () => import('@/layouts/AuthLayout.vue'),
    meta: { public: true },
    children: [
      {
        path: 'login',
        name: 'login',
        meta: { public: true },
        component: () => import('@/features/users/pages/LoginPage.vue'),
      },
      {
        path: 'unreachable',
        name: 'unreachable',
        meta: { public: true },
        component: () => import('@/features/users/pages/UnreachablePage.vue'),
      },
      {
        // Only for clients that choose their server (spec: client-apps, Choosing the server).
        path: 'server',
        name: 'server',
        meta: { public: true },
        component: () => import('@/features/client-apps/pages/ServerPage.vue'),
      },
      {
        path: 'setup',
        name: 'setup',
        meta: { public: true },
        component: () => import('@/features/users/pages/SetupPage.vue'),
      },
    ],
  },
  { path: '/:catchAll(.*)*', component: () => import('@/pages/NotFoundPage.vue') },
];

export default routes;
