import { test, expect } from '@playwright/test';
import path from 'path';
import fs from 'fs';
import os from 'os';

test.describe('ResearchPilot End-to-End Flow', () => {
  test('register -> workspace -> upload -> grounded citation -> honest abstention', async ({ page }) => {
    const uniqueEmail = `playwright_${Date.now()}@researchpilot.dev`;

    // 1. Navigate to Login & Create Account
    await page.goto('/login');
    await page.getByRole('button', { name: 'Create Account' }).click();
    await page.getByPlaceholder('researcher@lab.org').fill(uniqueEmail);
    await page.getByPlaceholder('••••••••').fill('SecurePass123!');
    await page.locator('form button[type="submit"]').click();

    // 2. Dashboard -> Create Workspace
    await expect(page).toHaveURL(/\/dashboard/);
    await page.getByRole('button', { name: /New Workspace/i }).click();
    await page.getByPlaceholder(/Distributed Consensus Papers/i).fill('Playwright E2E Lab');
    await page.getByRole('button', { name: /^Create$/ }).click();

    // 3. Workspace view -> Upload TXT document
    await expect(page).toHaveURL(/\/workspaces\//);
    const tmpFile = path.join(os.tmpdir(), `raft_e2e_${Date.now()}.txt`);
    fs.writeFileSync(
      tmpFile,
      'Raft Consensus Protocol\nIn Raft, randomized election timeouts are chosen between 150ms and 300ms.\nLeaders send periodic heartbeats every 50ms.',
      'utf-8',
    );

    await page.getByRole('button', { name: /Upload Document/i }).first().click();
    await page.locator('input[type="file"]').setInputFiles(tmpFile);
    await page.getByRole('button', { name: /Start Ingestion/i }).click();

    // Wait for exact status badge transition to Ready (covers cold-start embedder load)
    await expect(page.getByText('Ready', { exact: true }).first()).toBeVisible({ timeout: 45_000 });
    await expect(page.getByText('1 ready', { exact: true })).toBeVisible({ timeout: 10_000 });
    fs.unlinkSync(tmpFile);

    // 4. Ask Factual Question & Verify Interactive Citation Inspector
    const composer = page.getByPlaceholder(/Ask a question across selected research documents/i);
    await composer.fill('What is the range of randomized election timeouts in Raft?');
    await composer.press('Enter');

    await expect(page.getByText(/150ms and 300ms/i)).toBeVisible({ timeout: 20_000 });
    await page.getByRole('button', { name: /\[1\]/ }).first().click();
    await expect(page.getByText('Citation Inspector')).toBeVisible();
    await expect(page.getByText('Valid Context Passage')).toBeVisible();
    await expect(page.getByText('Verbatim Quote Support')).toBeVisible();

    // 5. Ask Unanswerable Question -> Verify Honest Abstention
    await composer.fill('What was the stock price of Apple xyznotfound in 2040?');
    await composer.press('Enter');
    await expect(page.getByText(/do not have sufficient evidence/i)).toBeVisible({ timeout: 20_000 });
  });
});
