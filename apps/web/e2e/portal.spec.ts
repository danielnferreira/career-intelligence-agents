import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { ptBR } from '../src/lib/i18n/pt-BR';

// Synthetic browser boundary only. Server authorization and PDF publication are
// exercised separately by backend, native Firestore and worker integration tests.
const opportunity = {
  id: 'synthetic-job', title: 'Synthetic delivery role', company: 'Example Company', atsSource: 'manual',
  canonicalUrl: 'https://example.com/job', verificationStatus: 'UNKNOWN', verifiedAt: null,
  verificationReason: null, workMode: 'UNKNOWN', location: null, language: 'PT', fitScore: null,
  confidenceScore: null, gapsCount: 0, mergedSourcesCount: 1, postedAt: null,
  discoveredAt: '2026-01-01T00:00:00Z', promptInjectionFlagged: false, salary: null,
  stage: 'DISCOVERED', sanitizedDescription: '<script>untrusted()</script> Synthetic description',
  aiSummary: null, requirements: [], matchedEvidence: [], gaps: []
};

async function syntheticApi(page: Page, jobs = false) {
  await page.route('**/graphql', async route => {
    await route.fulfill({ json: { data: {
      dashboardSummary: { activeVerifiedJobs: 0, highFitJobsCount: 0, cvsAwaitingReview: 0,
        manualApplicationsActive: 0, lastDiscoveryRunAt: null, pipelineCounts: {}, priorityOpportunities: [], activeRuns: [] },
      opportunities: jobs ? [opportunity] : [], opportunity,
      tailoredResumes: [], agentRuns: [], baseCvs: [], evidenceCitations: [], profile: null, preferences: null,
      marketIntelligence: { sampleSize: 0, periodStart: null, periodEnd: null, sources: [], limitations: [],
        salaryDisclosureRatePct: null, skillCoverage: [], workModeBreakdown: [], sourceHealth: [] },
      aiUsage: { periodLabel: 'synthetic', monthlyBudgetUsd: null, estimatedSpendUsd: 0, billedSpendUsd: null,
        lastBillingSyncAt: null, killSwitchActive: true, quotaStatus: 'UNKNOWN', byModel: [], byAgent: [] },
      confirmManualApplication: { id: opportunity.id, stage: 'APPLIED_MANUALLY' },
      deleteAccountCascade: { accepted: true, deleted: false, operationId: 'synthetic-erase', status: 'queued', correlationId: 'synthetic' }
    } } });
  });
}

for (const route of ['/', '/opportunities', '/opportunities/synthetic-job', '/profile', '/onboarding', '/cv-studio', '/resumes', '/kanban', '/agents', '/market', '/ai-usage', '/settings']) {
  test(`renders ${route} with accessible empty or unknown data`, async ({ page }) => {
    const failures: string[] = [];
    page.on('pageerror', error => failures.push(error.message));
    await syntheticApi(page);
    await page.goto(route);
    await expect(page.locator('main')).toBeVisible();
    await expect(page.locator('h2').first()).toBeVisible();
    await page.waitForLoadState('networkidle');
    expect(failures).toEqual([]);
    const report = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
    expect(report.violations.filter(item => ['serious', 'critical'].includes(item.impact ?? ''))).toEqual([]);
  });
}

test('manual application requires the dedicated confirmation form', async ({ page }) => {
  await syntheticApi(page, true);
  const calls: { query: string; variables: { input?: { confirmed: boolean; externalSubmissionUrl: string; submittedAtIso: string } } }[] = [];
  page.on('request', request => { if (request.url().endsWith('/graphql')) calls.push(request.postDataJSON()); });
  await page.goto('/kanban');
  await page.getByRole('combobox', { name: ptBR.kanban.moveStage }).selectOption('APPLIED_MANUALLY');
  await expect(page.getByRole('dialog')).toBeVisible();
  expect(calls.some(call => call.query.includes('mutation'))).toBe(false);
  await page.getByRole('button', { name: ptBR.kanban.confirmManualSubmit, exact: true }).click();
  await expect.poll(() => calls.find(call => call.query.includes('mutation ConfirmManualApplication'))).toBeTruthy();
  const input = calls.find(call => call.query.includes('mutation ConfirmManualApplication'))!.variables.input!;
  expect(input.confirmed).toBe(true);
  expect(input.externalSubmissionUrl).toBe(opportunity.canonicalUrl);
  expect(Number.isFinite(Date.parse(input.submittedAtIso))).toBe(true);
});

test('erasure request is shown as queued rather than completed', async ({ page }) => {
  await syntheticApi(page);
  await page.goto('/settings');
  await page.getByRole('button', { name: ptBR.settings.tabPrivacy, exact: true }).click();
  const remove = page.getByRole('button', { name: ptBR.settings.deleteAccount, exact: true });
  await expect(remove).toBeDisabled();
  await page.getByPlaceholder('EXCLUIR').fill('EXCLUIR');
  await remove.click();
  await expect(page.getByRole('status').filter({ hasText: 'synthetic-erase' })).toBeVisible();
});
