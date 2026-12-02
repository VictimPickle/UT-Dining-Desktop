import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: '.',
  testMatch: /runner\.spec\.mjs$/,
  timeout: 90000,
  workers: 1,
  use: { channel: 'chrome' },
});
