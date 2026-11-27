/**
 * GraphQL Operation Documents (ready for `graphql-codegen` once Codex publishes `packages/contracts/`).
 */

export const DASHBOARD_QUERY = /* GraphQL */ `
query DashboardSummary {
  dashboardSummary {
    activeVerifiedJobs
    highFitJobsCount
    cvsAwaitingReview
    manualApplicationsActive
    lastDiscoveryRunAt
    pipelineCounts
    priorityOpportunities {
      id title company atsSource canonicalUrl verificationStatus verifiedAt
      workMode location language fitScore confidenceScore gapsCount mergedSourcesCount
      salary { min max currency period disclosed }
      stage
    }
    activeRuns {
      runId correlationId workflowName trigger status startedAt updatedAt
      checkpointId modelTier totalTokens estimatedCostUsd errorCode errorMessage
    }
  }
}
`;

export const OPPORTUNITIES_QUERY = /* GraphQL */ `
query Opportunities($filter: OpportunityFilterInput) {
  opportunities(filter: $filter) {
    id title company atsSource canonicalUrl verificationStatus verifiedAt verificationReason
    workMode location language fitScore confidenceScore gapsCount mergedSourcesCount
    postedAt discoveredAt promptInjectionFlagged stage
    salary { min max currency period disclosed }
  }
}
`;

export const OPPORTUNITY_DETAIL_QUERY = /* GraphQL */ `
query OpportunityDetail($id: ID!) {
  opportunity(id: $id) {
    id title company atsSource canonicalUrl verificationStatus verifiedAt verificationReason
    workMode location language fitScore confidenceScore gapsCount mergedSourcesCount
    postedAt discoveredAt promptInjectionFlagged sanitizedDescription aiSummary stage
    salary { min max currency period disclosed }
    requirements { id text mandatory matchedEvidenceIds isGap }
    matchedEvidence { id sourceDocumentId sourceLanguage sourcePage section excerpt origin verifiedByUser }
    gaps
  }
}
`;

export const IMPORT_MANUAL_OPPORTUNITY_MUTATION = /* GraphQL */ `
mutation ImportManualOpportunity($url: String!, $rawDescription: String!, $title: String, $company: String) {
  importManualOpportunity(url: $url, rawDescription: $rawDescription, title: $title, company: $company) {
    id title company verificationStatus
  }
}
`;

export const TRIGGER_CV_ADAPTATION_MUTATION = /* GraphQL */ `
mutation TriggerCvAdaptation($jobId: ID!, $language: DocumentLanguage!) {
  triggerCvAdaptation(jobId: $jobId, language: $language) {
    runId status
  }
}
`;

export const RESUMES_QUERY = /* GraphQL */ `
query TailoredResumes {
  tailoredResumes {
    id jobId jobTitle company language versionNumber officialFilename storageObjectKey
    sha256 createdAt factQaStatus visualQaStatus selectableTextVerified
    pageCount overflowDetected approvalStatus approvedAt
    diffSegments { id section baseText tailoredText status evidenceIds }
    factQaChecks { id label status }
    evidenceMap { id sourceDocumentId sourceLanguage sourcePage section excerpt origin verifiedByUser }
  }
}
`;

export const APPROVE_RESUME_MUTATION = /* GraphQL */ `
mutation ApproveTailoredResume($resumeVersionId: ID!) {
  approveTailoredResume(resumeVersionId: $resumeVersionId) {
    id approvalStatus approvedAt
  }
}
`;

export const UPDATE_APPLICATION_STAGE_MUTATION = /* GraphQL */ `
mutation UpdateApplicationStage($jobId: ID!, $stage: ApplicationStage!) {
  updateApplicationStage(jobId: $jobId, stage: $stage) {
    id stage
  }
}
`;

export const CONFIRM_MANUAL_APPLICATION_MUTATION = /* GraphQL */ `
mutation ConfirmManualApplication($input: ManualApplicationInput!) {
  confirmManualApplication(input: $input) {
    id stage
  }
}
`;

export const DELETE_ACCOUNT_MUTATION = /* GraphQL */ `
mutation DeleteAccountCascade($confirmationToken: String!) {
  deleteAccountCascade(confirmationToken: $confirmationToken) {
    accepted operationId status deleted
    correlationId
  }
}
`;

export const AGENT_RUNS_QUERY = /* GraphQL */ `
query AgentRuns {
  agentRuns: workflowRecords {
    runId version correlationId workflowName trigger status startedAt updatedAt
    checkpointId modelTier totalTokens estimatedCostUsd errorCode errorMessage
    nodes { id label status modelUsed latencyMs inputTokens outputTokens estimatedCostUsd }
    sanitizedLogs { timestamp level nodeId message }
  }
}
`;

export const MARKET_INTELLIGENCE_QUERY = /* GraphQL */ `
query MarketIntelligence {
  marketIntelligence {
    sampleSize periodStart periodEnd sources limitations salaryDisclosureRatePct
    skillCoverage { skill demandCount candidateHasEvidence }
    workModeBreakdown { mode count }
    sourceHealth { source activeJobs lastFetchedAt healthy }
  }
}
`;

export const AI_USAGE_QUERY = /* GraphQL */ `
query AiUsage {
  aiUsage {
    periodLabel monthlyBudgetUsd estimatedSpendUsd billedSpendUsd lastBillingSyncAt
    killSwitchActive quotaStatus
    byModel { model calls inputTokens outputTokens estimatedCostUsd }
    byAgent { agentName runs totalTokens estimatedCostUsd }
  }
}
`;

export const PROFILE_QUERY = /* GraphQL */ `
query ProfileScreen {
  profile { id version profileData { displayName locale summary consentVersion } }
  preferences: searchPreferences { version preferencesData { region modalities minimumMatch roles timezone schedule scheduleEnabled excludedSources hybridCity autoDraftOptIn retentionDays } }
  baseCvs { id language filename sha256 uploadedAt pageCount immutable }
  evidenceCitations { id sourceDocumentId sourceLanguage sourcePage section excerpt origin verifiedByUser }
}
`;

export const SAVE_PROFILE_MUTATION = /* GraphQL */ `
mutation SaveProfile($input: ProfileUpdateInput!, $version: Int!) {
  updateProfileV2(input: $input, expectedVersion: $version) { record { id version } error { code message } }
}
`;

export const SAVE_PREFERENCES_MUTATION = /* GraphQL */ `
mutation SavePreferences($input: SearchPreferencesInput!, $version: Int!) {
  updateSearchPreferencesV2(input: $input, expectedVersion: $version) { record { id version } error { code message } }
}
`;

export const START_SEARCH_MUTATION = /* GraphQL */ `
mutation StartSearch($key: String!) {
  startSearch(idempotencyKey: $key) { record { id version } error { code message } }
}
`;
export const CANCEL_RUN_MUTATION = /* GraphQL */ `
mutation CancelRun($id: String!, $version: Int!) {
  cancelRun(runId: $id, expectedVersion: $version) { record { id version } error { code message } }
}
`;
export const RETRY_RUN_MUTATION = /* GraphQL */ `
mutation RetryRun($id: String!, $version: Int!) {
  retryRun(runId: $id, expectedVersion: $version) { record { id version } error { code message } }
}
`;
