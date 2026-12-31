import js from '@eslint/js';
import pluginQuasar from '@quasar/app-vite/eslint';
import prettierSkipFormatting from '@vue/eslint-config-prettier/skip-formatting';
import { defineConfigWithVueTs, vueTsConfigs } from '@vue/eslint-config-typescript';
import pluginVue from 'eslint-plugin-vue';
import globals from 'globals';

export default defineConfigWithVueTs(
  {
    ignores: [
      'dist/**',
      '.quasar/**',
      'coverage/**',
      'src-tauri/target/**',
      'src-tauri/gen/**',
      'src-capacitor/**',
    ],
  },
  pluginQuasar.configs.recommended(),
  js.configs.recommended,
  pluginVue.configs['flat/recommended'],
  {
    files: ['**/*.ts', '**/*.vue'],
    rules: {
      '@typescript-eslint/consistent-type-imports': ['error', { prefer: 'type-imports' }],
    },
  },
  vueTsConfigs.recommendedTypeChecked,
  {
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: { ...globals.browser, ...globals.node },
    },
    rules: {
      'prefer-promise-reject-errors': 'off',
      'vue/v-slot-style': ['warn', 'shorthand'],
      'vue/multi-word-component-names': 'off',
    },
  },
  {
    // Only platform/ knows the platform (ADR 0025): the server may not be where the page is.
    files: ['src/**/*.ts', 'src/**/*.vue'],
    ignores: ['src/platform/**'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['@tauri-apps/*', '@capacitor/*'],
              message: 'Use platform() (src/platform/).',
            },
          ],
        },
      ],
      'no-restricted-globals': [
        'error',
        { name: 'location', message: 'Use src/platform/: the server may be elsewhere.' },
      ],
      'no-restricted-properties': [
        'error',
        ...['globalThis', 'window', 'document'].map((object) => ({
          object,
          property: 'location',
          message: 'Use src/platform/: the server may be elsewhere.',
        })),
      ],
    },
  },
  {
    // Of the platform's files only those of the Android app may import Capacitor.
    files: ['src/platform/**/*.ts'],
    ignores: ['src/platform/android*'],
    rules: {
      'no-restricted-imports': [
        'error',
        { patterns: [{ group: ['@capacitor/*'], message: 'Only platform/android* uses it.' }] },
      ],
    },
  },
  {
    files: ['test/**/*.ts', '*.config.ts', '*.config.js'],
    extends: [vueTsConfigs.disableTypeChecked],
  },
  prettierSkipFormatting,
);
