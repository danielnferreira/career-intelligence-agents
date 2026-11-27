export type Maybe<T> = T | null;
export type InputMaybe<T> = Maybe<T>;
export type Exact<T extends { [key: string]: unknown }> = { [K in keyof T]: T[K] };
export type MakeOptional<T, K extends keyof T> = Omit<T, K> & { [SubKey in K]?: Maybe<T[SubKey]> };
export type MakeMaybe<T, K extends keyof T> = Omit<T, K> & { [SubKey in K]: Maybe<T[SubKey]> };
export type MakeEmpty<T extends { [key: string]: unknown }, K extends keyof T> = { [_ in K]?: never };
export type Incremental<T> = T | { [P in keyof T]?: P extends ' $fragmentName' | '__typename' ? T[P] : never };
/** All built-in and custom scalars, mapped to their actual values */
export type Scalars = {
  ID: { input: string; output: string; }
  String: { input: string; output: string; }
  Boolean: { input: boolean; output: boolean; }
  Int: { input: number; output: number; }
  Float: { input: number; output: number; }
  /** Date with time (isoformat) */
  DateTime: { input: string; output: string; }
  /** The `JSON` scalar type represents JSON values as specified by [ECMA-404](https://ecma-international.org/wp-content/uploads/ECMA-404_2nd_edition_december_2017.pdf). */
  JSON: { input: { [key: string]: unknown }; output: { [key: string]: unknown }; }
};

export type AgentDagNode = {
  __typename?: 'AgentDagNode';
  estimatedCostUsd: Maybe<Scalars['Float']['output']>;
  id: Scalars['String']['output'];
  inputTokens: Scalars['Int']['output'];
  label: Scalars['String']['output'];
  latencyMs: Maybe<Scalars['Float']['output']>;
  modelUsed: Maybe<Scalars['String']['output']>;
  outputTokens: Scalars['Int']['output'];
  status: Scalars['String']['output'];
};

export type AgentLogEntry = {
  __typename?: 'AgentLogEntry';
  level: Scalars['String']['output'];
  message: Scalars['String']['output'];
  nodeId: Scalars['String']['output'];
  timestamp: Scalars['DateTime']['output'];
};

export type AgentRunRecord = {
  __typename?: 'AgentRunRecord';
  checkpointId: Maybe<Scalars['String']['output']>;
  correlationId: Scalars['String']['output'];
  errorCode: Maybe<Scalars['String']['output']>;
  errorMessage: Maybe<Scalars['String']['output']>;
  estimatedCostUsd: Maybe<Scalars['Float']['output']>;
  modelTier: Maybe<Scalars['String']['output']>;
  nodes: Array<AgentDagNode>;
  runId: Scalars['ID']['output'];
  sanitizedLogs: Array<AgentLogEntry>;
  startedAt: Scalars['DateTime']['output'];
  status: Scalars['String']['output'];
  totalTokens: Scalars['Int']['output'];
  trigger: Scalars['String']['output'];
  updatedAt: Scalars['DateTime']['output'];
  version: Scalars['Int']['output'];
  workflowName: Scalars['String']['output'];
};

export type AgentUsage = {
  __typename?: 'AgentUsage';
  agentName: Scalars['String']['output'];
  estimatedCostUsd: Maybe<Scalars['Float']['output']>;
  runs: Scalars['Int']['output'];
  totalTokens: Scalars['Int']['output'];
};

export type AgentView = {
  __typename?: 'AgentView';
  agent: Scalars['String']['output'];
  completedAt: Maybe<Scalars['DateTime']['output']>;
  errorCode: Maybe<Scalars['String']['output']>;
  runId: Scalars['String']['output'];
  startedAt: Scalars['DateTime']['output'];
  state: Scalars['String']['output'];
};

export type AiUsageSummary = {
  __typename?: 'AiUsageSummary';
  billedSpendUsd: Maybe<Scalars['Float']['output']>;
  byAgent: Array<AgentUsage>;
  byModel: Array<ModelUsage>;
  estimatedSpendUsd: Maybe<Scalars['Float']['output']>;
  killSwitchActive: Scalars['Boolean']['output'];
  lastBillingSyncAt: Maybe<Scalars['DateTime']['output']>;
  monthlyBudgetUsd: Maybe<Scalars['Float']['output']>;
  periodLabel: Scalars['String']['output'];
  quotaStatus: Scalars['String']['output'];
};

export type ApplicationResult = {
  __typename?: 'ApplicationResult';
  id: Scalars['ID']['output'];
  stage: ApplicationStage;
};

export type ApplicationStage =
  | 'APPLIED_MANUALLY'
  | 'ARCHIVED'
  | 'CV_APPROVED'
  | 'CV_DRAFTING'
  | 'DISCOVERED'
  | 'INTERVIEWING'
  | 'OFFER'
  | 'READY_TO_APPLY'
  | 'REJECTED'
  | 'SHORTLISTED';

export type ApplicationStatus =
  | 'ARCHIVED'
  | 'FOUND'
  | 'INTERVIEW'
  | 'OFFER'
  | 'PREPARING'
  | 'READY'
  | 'REJECTED'
  | 'SELECTED'
  | 'SENT';

export type ApplicationView = {
  __typename?: 'ApplicationView';
  externalSubmissionUrl: Maybe<Scalars['String']['output']>;
  jobId: Scalars['String']['output'];
  manuallyConfirmed: Scalars['Boolean']['output'];
  notes: Scalars['String']['output'];
  resumeVersionId: Maybe<Scalars['String']['output']>;
  stage: Maybe<Scalars['String']['output']>;
  status: ApplicationStatus;
  submittedAt: Maybe<Scalars['DateTime']['output']>;
};

export type BaseCvDocument = {
  __typename?: 'BaseCvDocument';
  filename: Scalars['String']['output'];
  id: Scalars['ID']['output'];
  immutable: Scalars['Boolean']['output'];
  language: DocumentLanguage;
  pageCount: Scalars['Int']['output'];
  sha256: Scalars['String']['output'];
  uploadedAt: Scalars['DateTime']['output'];
};

export type CompensationView = {
  __typename?: 'CompensationView';
  currency: Maybe<Scalars['String']['output']>;
  maximum: Maybe<Scalars['Float']['output']>;
  minimum: Maybe<Scalars['Float']['output']>;
  period: Maybe<Scalars['String']['output']>;
};

export type DashboardSummary = {
  __typename?: 'DashboardSummary';
  activeRuns: Array<AgentRunRecord>;
  activeVerifiedJobs: Scalars['Int']['output'];
  cvsAwaitingReview: Scalars['Int']['output'];
  highFitJobsCount: Scalars['Int']['output'];
  lastDiscoveryRunAt: Maybe<Scalars['DateTime']['output']>;
  manualApplicationsActive: Scalars['Int']['output'];
  pipelineCounts: Scalars['JSON']['output'];
  priorityOpportunities: Array<Opportunity>;
};

export type DiffSegment = {
  __typename?: 'DiffSegment';
  baseText: Scalars['String']['output'];
  evidenceIds: Array<Scalars['String']['output']>;
  id: Scalars['String']['output'];
  section: Scalars['String']['output'];
  status: Scalars['String']['output'];
  tailoredText: Scalars['String']['output'];
};

export type DocumentLanguage =
  | 'EN'
  | 'PT';

export type EvidenceCitation = {
  __typename?: 'EvidenceCitation';
  excerpt: Scalars['String']['output'];
  id: Scalars['ID']['output'];
  origin: Scalars['String']['output'];
  section: Scalars['String']['output'];
  sourceDocumentId: Scalars['ID']['output'];
  sourceLanguage: DocumentLanguage;
  sourcePage: Scalars['Int']['output'];
  verifiedByUser: Scalars['Boolean']['output'];
};

export type EvidenceView = {
  __typename?: 'EvidenceView';
  category: Scalars['String']['output'];
  certifications: Array<Scalars['String']['output']>;
  company: Maybe<Scalars['String']['output']>;
  documentId: Scalars['String']['output'];
  endDate: Maybe<Scalars['String']['output']>;
  excerpt: Scalars['String']['output'];
  language: Language;
  metrics: Array<Scalars['String']['output']>;
  page: Scalars['Int']['output'];
  provenance: ProvenanceView;
  role: Maybe<Scalars['String']['output']>;
  section: Scalars['String']['output'];
  startDate: Maybe<Scalars['String']['output']>;
  technologies: Array<Scalars['String']['output']>;
  userVerified: Scalars['Boolean']['output'];
  verified: Scalars['Boolean']['output'];
};

export type Identity = {
  __typename?: 'Identity';
  tenantId: Scalars['String']['output'];
  userId: Scalars['String']['output'];
};

export type JobFilterInput = {
  archived?: InputMaybe<Scalars['Boolean']['input']>;
  search?: InputMaybe<Scalars['String']['input']>;
  source?: InputMaybe<Scalars['String']['input']>;
  status?: InputMaybe<VerificationStatus>;
  workMode?: InputMaybe<Scalars['String']['input']>;
};

export type JobRequirement = {
  __typename?: 'JobRequirement';
  id: Scalars['ID']['output'];
  isGap: Scalars['Boolean']['output'];
  mandatory: Scalars['Boolean']['output'];
  matchedEvidenceIds: Array<Scalars['String']['output']>;
  text: Scalars['String']['output'];
};

export type JobSort =
  | 'ID_ASC'
  | 'NEWEST'
  | 'OLDEST'
  | 'TITLE';

export type JobView = {
  __typename?: 'JobView';
  archived: Scalars['Boolean']['output'];
  assessmentId: Maybe<Scalars['String']['output']>;
  assessmentProfileVersion: Maybe<Scalars['Int']['output']>;
  canonicalUrl: Maybe<Scalars['String']['output']>;
  company: Maybe<Scalars['String']['output']>;
  contentHash: Scalars['String']['output'];
  description: Scalars['String']['output'];
  fitScore: Maybe<Scalars['Float']['output']>;
  language: Maybe<Language>;
  location: Maybe<Scalars['String']['output']>;
  salary: Maybe<CompensationView>;
  source: Scalars['String']['output'];
  status: VerificationStatus;
  title: Scalars['String']['output'];
  trust: Scalars['String']['output'];
  verifiedAt: Maybe<Scalars['DateTime']['output']>;
  workMode: Scalars['String']['output'];
};

export type Language =
  | 'EN'
  | 'PT';

export type ManualApplicationInput = {
  attachedResumeVersionId?: InputMaybe<Scalars['ID']['input']>;
  confirmed?: Scalars['Boolean']['input'];
  externalSubmissionUrl: Scalars['String']['input'];
  jobId: Scalars['ID']['input'];
  notes?: Scalars['String']['input'];
  submittedAtIso: Scalars['DateTime']['input'];
};

export type MarketIntelligence = {
  __typename?: 'MarketIntelligence';
  limitations: Array<Scalars['String']['output']>;
  periodEnd: Maybe<Scalars['DateTime']['output']>;
  periodStart: Maybe<Scalars['DateTime']['output']>;
  salaryDisclosureRatePct: Maybe<Scalars['Float']['output']>;
  sampleSize: Scalars['Int']['output'];
  skillCoverage: Array<SkillCoverage>;
  sourceHealth: Array<SourceHealth>;
  sources: Array<Scalars['String']['output']>;
  workModeBreakdown: Array<WorkModeCount>;
};

export type MarketView = {
  __typename?: 'MarketView';
  limitations: Array<Scalars['String']['output']>;
  periodEnd: Scalars['DateTime']['output'];
  periodStart: Scalars['DateTime']['output'];
  sampleSize: Scalars['Int']['output'];
  sources: Array<Scalars['String']['output']>;
  summary: Scalars['String']['output'];
};

export type MatchAssessmentView = {
  __typename?: 'MatchAssessmentView';
  assessments: Array<RequirementAssessmentView>;
  confidence: Scalars['Float']['output'];
  disclaimer: Scalars['String']['output'];
  fitScore: Scalars['Float']['output'];
  jobId: Scalars['String']['output'];
  jobSnapshotId: Scalars['String']['output'];
  profileVersion: Scalars['Int']['output'];
  weightsVersion: Scalars['String']['output'];
};

export type ModelUsage = {
  __typename?: 'ModelUsage';
  calls: Scalars['Int']['output'];
  estimatedCostUsd: Maybe<Scalars['Float']['output']>;
  inputTokens: Scalars['Int']['output'];
  model: Scalars['String']['output'];
  outputTokens: Scalars['Int']['output'];
};

export type Mutation = {
  __typename?: 'Mutation';
  approveResume: MutationResult;
  approveTailoredResume: TailoredResume;
  archiveJob: MutationResult;
  cancelRun: MutationResult;
  confirmManualApplication: ApplicationResult;
  deleteAccountCascade: PrivacyResult;
  deleteData: MutationResult;
  importJobDescription: MutationResult;
  importJobUrl: MutationResult;
  importManualOpportunity: Opportunity;
  registerTemplate: MutationResult;
  requestMatch: MutationResult;
  requestResume: MutationResult;
  requestResumeV2: MutationResult;
  retryRun: MutationResult;
  startSearch: MutationResult;
  triggerCvAdaptation: RunResult;
  updateApplicationStage: ApplicationResult;
  updateApplicationStatus: MutationResult;
  updateProfile: MutationResult;
  updateProfileV2: MutationResult;
  updateSearchPreferences: MutationResult;
  updateSearchPreferencesV2: MutationResult;
};


export type MutationApproveResumeArgs = {
  expectedVersion: Scalars['Int']['input'];
  resumeVersionId: Scalars['String']['input'];
};


export type MutationApproveTailoredResumeArgs = {
  resumeVersionId: Scalars['ID']['input'];
};


export type MutationArchiveJobArgs = {
  expectedVersion: Scalars['Int']['input'];
  jobId: Scalars['String']['input'];
};


export type MutationCancelRunArgs = {
  expectedVersion: Scalars['Int']['input'];
  runId: Scalars['String']['input'];
};


export type MutationConfirmManualApplicationArgs = {
  input: ManualApplicationInput;
};


export type MutationDeleteAccountCascadeArgs = {
  confirmationToken: Scalars['String']['input'];
};


export type MutationDeleteDataArgs = {
  confirmed?: Scalars['Boolean']['input'];
  idempotencyKey: Scalars['String']['input'];
};


export type MutationImportJobDescriptionArgs = {
  input: Scalars['JSON']['input'];
};


export type MutationImportJobUrlArgs = {
  idempotencyKey: Scalars['String']['input'];
  url: Scalars['String']['input'];
};


export type MutationImportManualOpportunityArgs = {
  company?: InputMaybe<Scalars['String']['input']>;
  rawDescription: Scalars['String']['input'];
  title?: InputMaybe<Scalars['String']['input']>;
  url: Scalars['String']['input'];
};


export type MutationRegisterTemplateArgs = {
  templateId: Scalars['String']['input'];
};


export type MutationRequestMatchArgs = {
  idempotencyKey: Scalars['String']['input'];
  jobId: Scalars['String']['input'];
};


export type MutationRequestResumeArgs = {
  idempotencyKey: Scalars['String']['input'];
  jobId: Scalars['String']['input'];
};


export type MutationRequestResumeV2Args = {
  idempotencyKey: Scalars['String']['input'];
  jobId: Scalars['String']['input'];
  templateId: Scalars['String']['input'];
};


export type MutationRetryRunArgs = {
  expectedVersion: Scalars['Int']['input'];
  runId: Scalars['String']['input'];
};


export type MutationStartSearchArgs = {
  idempotencyKey: Scalars['String']['input'];
};


export type MutationTriggerCvAdaptationArgs = {
  jobId: Scalars['ID']['input'];
  language: DocumentLanguage;
};


export type MutationUpdateApplicationStageArgs = {
  jobId: Scalars['ID']['input'];
  stage: ApplicationStage;
};


export type MutationUpdateApplicationStatusArgs = {
  expectedVersion: Scalars['Int']['input'];
  jobId: Scalars['String']['input'];
  manuallyConfirmed?: Scalars['Boolean']['input'];
  status: Scalars['String']['input'];
};


export type MutationUpdateProfileArgs = {
  expectedVersion: Scalars['Int']['input'];
  input: Scalars['JSON']['input'];
};


export type MutationUpdateProfileV2Args = {
  expectedVersion: Scalars['Int']['input'];
  input: ProfileUpdateInput;
};


export type MutationUpdateSearchPreferencesArgs = {
  expectedVersion: Scalars['Int']['input'];
  input: Scalars['JSON']['input'];
};


export type MutationUpdateSearchPreferencesV2Args = {
  expectedVersion: Scalars['Int']['input'];
  input: SearchPreferencesInput;
};

export type MutationError = {
  __typename?: 'MutationError';
  code: Scalars['String']['output'];
  message: Scalars['String']['output'];
};

export type MutationResult = {
  __typename?: 'MutationResult';
  error: Maybe<MutationError>;
  record: Maybe<Record>;
};

export type Opportunity = {
  __typename?: 'Opportunity';
  aiSummary: Maybe<Scalars['String']['output']>;
  atsSource: Scalars['String']['output'];
  canonicalUrl: Maybe<Scalars['String']['output']>;
  company: Maybe<Scalars['String']['output']>;
  confidenceScore: Maybe<Scalars['Float']['output']>;
  discoveredAt: Scalars['DateTime']['output'];
  fitScore: Maybe<Scalars['Float']['output']>;
  gaps: Array<Scalars['String']['output']>;
  gapsCount: Scalars['Int']['output'];
  id: Scalars['ID']['output'];
  language: Maybe<DocumentLanguage>;
  location: Maybe<Scalars['String']['output']>;
  matchedEvidence: Array<EvidenceCitation>;
  mergedSourcesCount: Scalars['Int']['output'];
  postedAt: Maybe<Scalars['DateTime']['output']>;
  promptInjectionFlagged: Scalars['Boolean']['output'];
  requirements: Array<JobRequirement>;
  salary: Maybe<SalaryRange>;
  sanitizedDescription: Scalars['String']['output'];
  stage: ApplicationStage;
  title: Scalars['String']['output'];
  verificationReason: Maybe<Scalars['String']['output']>;
  verificationStatus: Scalars['String']['output'];
  verifiedAt: Maybe<Scalars['DateTime']['output']>;
  workMode: Scalars['String']['output'];
};

export type OpportunityFilterInput = {
  hasSalaryOnly?: Scalars['Boolean']['input'];
  limit?: Scalars['Int']['input'];
  minFitScore?: InputMaybe<Scalars['Float']['input']>;
  search?: InputMaybe<Scalars['String']['input']>;
  source?: InputMaybe<Scalars['String']['input']>;
  verificationStatus?: InputMaybe<Scalars['String']['input']>;
  workMode?: InputMaybe<Scalars['String']['input']>;
};

export type Page = {
  __typename?: 'Page';
  nextCursor: Maybe<Scalars['String']['output']>;
  nodes: Array<Record>;
};

export type PageTextView = {
  __typename?: 'PageTextView';
  page: Scalars['Int']['output'];
  text: Scalars['String']['output'];
};

export type PreferencesView = {
  __typename?: 'PreferencesView';
  autoDraftOptIn: Scalars['Boolean']['output'];
  excludedSources: Array<Scalars['String']['output']>;
  hybridCity: Scalars['String']['output'];
  minimumMatch: Scalars['Int']['output'];
  modalities: Array<Scalars['String']['output']>;
  region: Scalars['String']['output'];
  retentionDays: Scalars['Int']['output'];
  roles: Array<Scalars['String']['output']>;
  schedule: Scalars['String']['output'];
  scheduleEnabled: Scalars['Boolean']['output'];
  timezone: Scalars['String']['output'];
};

export type PrivacyResult = {
  __typename?: 'PrivacyResult';
  accepted: Scalars['Boolean']['output'];
  correlationId: Scalars['String']['output'];
  deleted: Scalars['Boolean']['output'];
  operationId: Scalars['ID']['output'];
  status: Scalars['String']['output'];
};

export type ProfileUpdateInput = {
  consentVersion: Scalars['String']['input'];
  displayName: Scalars['String']['input'];
  locale?: Scalars['String']['input'];
  summary?: Scalars['String']['input'];
};

export type ProfileView = {
  __typename?: 'ProfileView';
  consentVersion: Scalars['String']['output'];
  displayName: Scalars['String']['output'];
  evidenceIds: Array<Scalars['String']['output']>;
  locale: Scalars['String']['output'];
  summary: Scalars['String']['output'];
};

export type ProvenanceView = {
  __typename?: 'ProvenanceView';
  collectedAt: Maybe<Scalars['DateTime']['output']>;
  contentHash: Maybe<Scalars['String']['output']>;
  excerpt: Maybe<Scalars['String']['output']>;
  source: Scalars['String']['output'];
  sourceVersion: Maybe<Scalars['String']['output']>;
  url: Maybe<Scalars['String']['output']>;
  verifiedAt: Maybe<Scalars['DateTime']['output']>;
};

export type QaCheckItem = {
  __typename?: 'QaCheckItem';
  id: Scalars['String']['output'];
  label: Scalars['String']['output'];
  status: Scalars['String']['output'];
};

export type Query = {
  __typename?: 'Query';
  agentRuns: Page;
  aiUsage: AiUsageSummary;
  applications: Page;
  baseCvs: Array<BaseCvDocument>;
  dashboardSummary: DashboardSummary;
  evidence: Page;
  evidenceCitations: Array<EvidenceCitation>;
  job: Maybe<Record>;
  jobs: Page;
  marketInsights: Page;
  marketIntelligence: MarketIntelligence;
  matchAssessments: Page;
  me: Identity;
  opportunities: Array<Opportunity>;
  opportunity: Maybe<Opportunity>;
  profile: Maybe<Record>;
  resumeTemplates: Page;
  resumeVersions: Page;
  searchPreferences: Maybe<Record>;
  tailoredResumes: Array<TailoredResume>;
  usage: Page;
  workflowRecords: Array<AgentRunRecord>;
  workflowRuns: Page;
};


export type QueryAgentRunsArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};


export type QueryApplicationsArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};


export type QueryEvidenceArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};


export type QueryJobArgs = {
  id: Scalars['String']['input'];
};


export type QueryJobsArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  filter?: InputMaybe<JobFilterInput>;
  first?: Scalars['Int']['input'];
  sort?: JobSort;
};


export type QueryMarketInsightsArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};


export type QueryMatchAssessmentsArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};


export type QueryOpportunitiesArgs = {
  filter?: InputMaybe<OpportunityFilterInput>;
};


export type QueryOpportunityArgs = {
  id: Scalars['ID']['input'];
};


export type QueryResumeTemplatesArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};


export type QueryResumeVersionsArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};


export type QueryUsageArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};


export type QueryWorkflowRunsArgs = {
  after?: InputMaybe<Scalars['String']['input']>;
  first?: Scalars['Int']['input'];
};

export type Record = {
  __typename?: 'Record';
  agentData: Maybe<AgentView>;
  applicationData: Maybe<ApplicationView>;
  createdAt: Scalars['String']['output'];
  data: Scalars['JSON']['output'];
  evidenceData: Maybe<EvidenceView>;
  id: Scalars['ID']['output'];
  jobData: Maybe<JobView>;
  marketData: Maybe<MarketView>;
  matchData: Maybe<MatchAssessmentView>;
  preferencesData: Maybe<PreferencesView>;
  profileData: Maybe<ProfileView>;
  resumeData: Maybe<ResumeVersionView>;
  templateData: Maybe<TemplateView>;
  updatedAt: Scalars['String']['output'];
  usageData: Maybe<UsageView>;
  version: Scalars['Int']['output'];
  workflowData: Maybe<WorkflowView>;
};

export type RequirementAssessmentView = {
  __typename?: 'RequirementAssessmentView';
  evidenceIds: Array<Scalars['String']['output']>;
  rationale: Scalars['String']['output'];
  requirementId: Scalars['String']['output'];
  score: Scalars['Float']['output'];
  status: Scalars['String']['output'];
  weight: Scalars['Float']['output'];
};

export type ResumeDiffView = {
  __typename?: 'ResumeDiffView';
  baseText: Scalars['String']['output'];
  evidenceIds: Array<Scalars['String']['output']>;
  id: Scalars['String']['output'];
  section: Scalars['String']['output'];
  status: Scalars['String']['output'];
  tailoredText: Scalars['String']['output'];
};

export type ResumeVersionView = {
  __typename?: 'ResumeVersionView';
  approval: Scalars['String']['output'];
  approvedAt: Maybe<Scalars['DateTime']['output']>;
  approvedBy: Maybe<Scalars['String']['output']>;
  changes: Array<Scalars['String']['output']>;
  diffSegments: Array<ResumeDiffView>;
  evidenceIds: Array<Scalars['String']['output']>;
  expectedPageCount: Scalars['Int']['output'];
  factualQa: Scalars['String']['output'];
  filename: Scalars['String']['output'];
  jobId: Scalars['String']['output'];
  jobSnapshotId: Scalars['String']['output'];
  language: Language;
  modelUsed: Scalars['String']['output'];
  objectKey: Scalars['String']['output'];
  pageCount: Scalars['Int']['output'];
  profileVersion: Scalars['Int']['output'];
  sha256: Scalars['String']['output'];
  size: Scalars['Int']['output'];
  templateId: Scalars['String']['output'];
  textQa: Scalars['String']['output'];
  versionId: Scalars['String']['output'];
  visualQa: Scalars['String']['output'];
};

export type RunResult = {
  __typename?: 'RunResult';
  runId: Scalars['ID']['output'];
  status: Scalars['String']['output'];
};

export type SalaryRange = {
  __typename?: 'SalaryRange';
  currency: Maybe<Scalars['String']['output']>;
  disclosed: Scalars['Boolean']['output'];
  max: Maybe<Scalars['Float']['output']>;
  min: Maybe<Scalars['Float']['output']>;
  period: Maybe<Scalars['String']['output']>;
};

export type SearchPreferencesInput = {
  autoDraftOptIn?: Scalars['Boolean']['input'];
  excludedSources?: Array<Scalars['String']['input']>;
  hybridCity?: Scalars['String']['input'];
  minimumMatch?: Scalars['Int']['input'];
  modalities?: Array<Scalars['String']['input']>;
  region?: Scalars['String']['input'];
  retentionDays?: Scalars['Int']['input'];
  roles?: Array<Scalars['String']['input']>;
  schedule?: Scalars['String']['input'];
  scheduleEnabled?: Scalars['Boolean']['input'];
  timezone?: Scalars['String']['input'];
};

export type SkillCoverage = {
  __typename?: 'SkillCoverage';
  candidateHasEvidence: Scalars['Boolean']['output'];
  demandCount: Scalars['Int']['output'];
  skill: Scalars['String']['output'];
};

export type SourceHealth = {
  __typename?: 'SourceHealth';
  activeJobs: Scalars['Int']['output'];
  healthy: Maybe<Scalars['Boolean']['output']>;
  lastFetchedAt: Maybe<Scalars['DateTime']['output']>;
  source: Scalars['String']['output'];
};

export type TailoredResume = {
  __typename?: 'TailoredResume';
  approvalStatus: Scalars['String']['output'];
  approvedAt: Maybe<Scalars['DateTime']['output']>;
  company: Maybe<Scalars['String']['output']>;
  createdAt: Scalars['DateTime']['output'];
  diffSegments: Array<DiffSegment>;
  evidenceMap: Array<EvidenceCitation>;
  factQaChecks: Array<QaCheckItem>;
  factQaStatus: Scalars['String']['output'];
  id: Scalars['ID']['output'];
  jobId: Scalars['ID']['output'];
  jobTitle: Scalars['String']['output'];
  language: DocumentLanguage;
  officialFilename: Scalars['String']['output'];
  overflowDetected: Scalars['Boolean']['output'];
  pageCount: Scalars['Int']['output'];
  selectableTextVerified: Scalars['Boolean']['output'];
  sha256: Scalars['String']['output'];
  storageObjectKey: Scalars['String']['output'];
  versionNumber: Scalars['Int']['output'];
  visualQaStatus: Scalars['String']['output'];
};

export type TemplateView = {
  __typename?: 'TemplateView';
  evidenceReview: Scalars['String']['output'];
  filename: Scalars['String']['output'];
  language: Language;
  mimeType: Scalars['String']['output'];
  objectKey: Scalars['String']['output'];
  pageCount: Scalars['Int']['output'];
  pages: Array<PageTextView>;
  sha256: Scalars['String']['output'];
  size: Scalars['Int']['output'];
  source: Scalars['String']['output'];
  trust: Scalars['String']['output'];
};

export type UsageView = {
  __typename?: 'UsageView';
  agent: Scalars['String']['output'];
  billedCostUsd: Maybe<Scalars['Float']['output']>;
  errorCode: Maybe<Scalars['String']['output']>;
  estimatedCostUsd: Maybe<Scalars['Float']['output']>;
  inputTokens: Scalars['Int']['output'];
  latencyMs: Scalars['Float']['output'];
  model: Scalars['String']['output'];
  outputTokens: Scalars['Int']['output'];
  runId: Scalars['String']['output'];
  success: Scalars['Boolean']['output'];
  usageKnown: Scalars['Boolean']['output'];
};

export type VerificationStatus =
  | 'ACTIVE'
  | 'CLOSED'
  | 'UNKNOWN';

export type WorkModeCount = {
  __typename?: 'WorkModeCount';
  count: Scalars['Int']['output'];
  mode: Scalars['String']['output'];
};

export type WorkflowView = {
  __typename?: 'WorkflowView';
  attempts: Scalars['Int']['output'];
  completedAt: Maybe<Scalars['DateTime']['output']>;
  lastErrorCode: Maybe<Scalars['String']['output']>;
  leaseExpiresAt: Maybe<Scalars['DateTime']['output']>;
  resultVersionIds: Array<Scalars['String']['output']>;
  retryAfter: Maybe<Scalars['DateTime']['output']>;
  state: Scalars['String']['output'];
  tokenBudget: Maybe<Scalars['Int']['output']>;
  usedTokens: Scalars['Int']['output'];
};

export type DashboardSummaryQueryVariables = Exact<{ [key: string]: never; }>;


export type DashboardSummaryQuery = { __typename?: 'Query', dashboardSummary: { __typename?: 'DashboardSummary', activeVerifiedJobs: number, highFitJobsCount: number, cvsAwaitingReview: number, manualApplicationsActive: number, lastDiscoveryRunAt: string | null, pipelineCounts: { [key: string]: unknown }, priorityOpportunities: Array<{ __typename?: 'Opportunity', id: string, title: string, company: string | null, atsSource: string, canonicalUrl: string | null, verificationStatus: string, verifiedAt: string | null, workMode: string, location: string | null, language: DocumentLanguage | null, fitScore: number | null, confidenceScore: number | null, gapsCount: number, mergedSourcesCount: number, stage: ApplicationStage, salary: { __typename?: 'SalaryRange', min: number | null, max: number | null, currency: string | null, period: string | null, disclosed: boolean } | null }>, activeRuns: Array<{ __typename?: 'AgentRunRecord', runId: string, correlationId: string, workflowName: string, trigger: string, status: string, startedAt: string, updatedAt: string, checkpointId: string | null, modelTier: string | null, totalTokens: number, estimatedCostUsd: number | null, errorCode: string | null, errorMessage: string | null }> } };

export type OpportunitiesQueryVariables = Exact<{
  filter?: InputMaybe<OpportunityFilterInput>;
}>;


export type OpportunitiesQuery = { __typename?: 'Query', opportunities: Array<{ __typename?: 'Opportunity', id: string, title: string, company: string | null, atsSource: string, canonicalUrl: string | null, verificationStatus: string, verifiedAt: string | null, verificationReason: string | null, workMode: string, location: string | null, language: DocumentLanguage | null, fitScore: number | null, confidenceScore: number | null, gapsCount: number, mergedSourcesCount: number, postedAt: string | null, discoveredAt: string, promptInjectionFlagged: boolean, stage: ApplicationStage, salary: { __typename?: 'SalaryRange', min: number | null, max: number | null, currency: string | null, period: string | null, disclosed: boolean } | null }> };

export type OpportunityDetailQueryVariables = Exact<{
  id: Scalars['ID']['input'];
}>;


export type OpportunityDetailQuery = { __typename?: 'Query', opportunity: { __typename?: 'Opportunity', id: string, title: string, company: string | null, atsSource: string, canonicalUrl: string | null, verificationStatus: string, verifiedAt: string | null, verificationReason: string | null, workMode: string, location: string | null, language: DocumentLanguage | null, fitScore: number | null, confidenceScore: number | null, gapsCount: number, mergedSourcesCount: number, postedAt: string | null, discoveredAt: string, promptInjectionFlagged: boolean, sanitizedDescription: string, aiSummary: string | null, stage: ApplicationStage, gaps: Array<string>, salary: { __typename?: 'SalaryRange', min: number | null, max: number | null, currency: string | null, period: string | null, disclosed: boolean } | null, requirements: Array<{ __typename?: 'JobRequirement', id: string, text: string, mandatory: boolean, matchedEvidenceIds: Array<string>, isGap: boolean }>, matchedEvidence: Array<{ __typename?: 'EvidenceCitation', id: string, sourceDocumentId: string, sourceLanguage: DocumentLanguage, sourcePage: number, section: string, excerpt: string, origin: string, verifiedByUser: boolean }> } | null };

export type ImportManualOpportunityMutationVariables = Exact<{
  url: Scalars['String']['input'];
  rawDescription: Scalars['String']['input'];
  title?: InputMaybe<Scalars['String']['input']>;
  company?: InputMaybe<Scalars['String']['input']>;
}>;


export type ImportManualOpportunityMutation = { __typename?: 'Mutation', importManualOpportunity: { __typename?: 'Opportunity', id: string, title: string, company: string | null, verificationStatus: string } };

export type TriggerCvAdaptationMutationVariables = Exact<{
  jobId: Scalars['ID']['input'];
  language: DocumentLanguage;
}>;


export type TriggerCvAdaptationMutation = { __typename?: 'Mutation', triggerCvAdaptation: { __typename?: 'RunResult', runId: string, status: string } };

export type TailoredResumesQueryVariables = Exact<{ [key: string]: never; }>;


export type TailoredResumesQuery = { __typename?: 'Query', tailoredResumes: Array<{ __typename?: 'TailoredResume', id: string, jobId: string, jobTitle: string, company: string | null, language: DocumentLanguage, versionNumber: number, officialFilename: string, storageObjectKey: string, sha256: string, createdAt: string, factQaStatus: string, visualQaStatus: string, selectableTextVerified: boolean, pageCount: number, overflowDetected: boolean, approvalStatus: string, approvedAt: string | null, diffSegments: Array<{ __typename?: 'DiffSegment', id: string, section: string, baseText: string, tailoredText: string, status: string, evidenceIds: Array<string> }>, factQaChecks: Array<{ __typename?: 'QaCheckItem', id: string, label: string, status: string }>, evidenceMap: Array<{ __typename?: 'EvidenceCitation', id: string, sourceDocumentId: string, sourceLanguage: DocumentLanguage, sourcePage: number, section: string, excerpt: string, origin: string, verifiedByUser: boolean }> }> };

export type ApproveTailoredResumeMutationVariables = Exact<{
  resumeVersionId: Scalars['ID']['input'];
}>;


export type ApproveTailoredResumeMutation = { __typename?: 'Mutation', approveTailoredResume: { __typename?: 'TailoredResume', id: string, approvalStatus: string, approvedAt: string | null } };

export type UpdateApplicationStageMutationVariables = Exact<{
  jobId: Scalars['ID']['input'];
  stage: ApplicationStage;
}>;


export type UpdateApplicationStageMutation = { __typename?: 'Mutation', updateApplicationStage: { __typename?: 'ApplicationResult', id: string, stage: ApplicationStage } };

export type ConfirmManualApplicationMutationVariables = Exact<{
  input: ManualApplicationInput;
}>;


export type ConfirmManualApplicationMutation = { __typename?: 'Mutation', confirmManualApplication: { __typename?: 'ApplicationResult', id: string, stage: ApplicationStage } };

export type DeleteAccountCascadeMutationVariables = Exact<{
  confirmationToken: Scalars['String']['input'];
}>;


export type DeleteAccountCascadeMutation = { __typename?: 'Mutation', deleteAccountCascade: { __typename?: 'PrivacyResult', accepted: boolean, operationId: string, status: string, deleted: boolean, correlationId: string } };

export type AgentRunsQueryVariables = Exact<{ [key: string]: never; }>;


export type AgentRunsQuery = { __typename?: 'Query', agentRuns: Array<{ __typename?: 'AgentRunRecord', runId: string, version: number, correlationId: string, workflowName: string, trigger: string, status: string, startedAt: string, updatedAt: string, checkpointId: string | null, modelTier: string | null, totalTokens: number, estimatedCostUsd: number | null, errorCode: string | null, errorMessage: string | null, nodes: Array<{ __typename?: 'AgentDagNode', id: string, label: string, status: string, modelUsed: string | null, latencyMs: number | null, inputTokens: number, outputTokens: number, estimatedCostUsd: number | null }>, sanitizedLogs: Array<{ __typename?: 'AgentLogEntry', timestamp: string, level: string, nodeId: string, message: string }> }> };

export type MarketIntelligenceQueryVariables = Exact<{ [key: string]: never; }>;


export type MarketIntelligenceQuery = { __typename?: 'Query', marketIntelligence: { __typename?: 'MarketIntelligence', sampleSize: number, periodStart: string | null, periodEnd: string | null, sources: Array<string>, limitations: Array<string>, salaryDisclosureRatePct: number | null, skillCoverage: Array<{ __typename?: 'SkillCoverage', skill: string, demandCount: number, candidateHasEvidence: boolean }>, workModeBreakdown: Array<{ __typename?: 'WorkModeCount', mode: string, count: number }>, sourceHealth: Array<{ __typename?: 'SourceHealth', source: string, activeJobs: number, lastFetchedAt: string | null, healthy: boolean | null }> } };

export type AiUsageQueryVariables = Exact<{ [key: string]: never; }>;


export type AiUsageQuery = { __typename?: 'Query', aiUsage: { __typename?: 'AiUsageSummary', periodLabel: string, monthlyBudgetUsd: number | null, estimatedSpendUsd: number | null, billedSpendUsd: number | null, lastBillingSyncAt: string | null, killSwitchActive: boolean, quotaStatus: string, byModel: Array<{ __typename?: 'ModelUsage', model: string, calls: number, inputTokens: number, outputTokens: number, estimatedCostUsd: number | null }>, byAgent: Array<{ __typename?: 'AgentUsage', agentName: string, runs: number, totalTokens: number, estimatedCostUsd: number | null }> } };

export type ProfileScreenQueryVariables = Exact<{ [key: string]: never; }>;


export type ProfileScreenQuery = { __typename?: 'Query', profile: { __typename?: 'Record', id: string, version: number, profileData: { __typename?: 'ProfileView', displayName: string, locale: string, summary: string, consentVersion: string } | null } | null, preferences: { __typename?: 'Record', version: number, preferencesData: { __typename?: 'PreferencesView', region: string, modalities: Array<string>, minimumMatch: number, roles: Array<string>, timezone: string, schedule: string, scheduleEnabled: boolean, excludedSources: Array<string>, hybridCity: string, autoDraftOptIn: boolean, retentionDays: number } | null } | null, baseCvs: Array<{ __typename?: 'BaseCvDocument', id: string, language: DocumentLanguage, filename: string, sha256: string, uploadedAt: string, pageCount: number, immutable: boolean }>, evidenceCitations: Array<{ __typename?: 'EvidenceCitation', id: string, sourceDocumentId: string, sourceLanguage: DocumentLanguage, sourcePage: number, section: string, excerpt: string, origin: string, verifiedByUser: boolean }> };

export type SaveProfileMutationVariables = Exact<{
  input: ProfileUpdateInput;
  version: Scalars['Int']['input'];
}>;


export type SaveProfileMutation = { __typename?: 'Mutation', updateProfileV2: { __typename?: 'MutationResult', record: { __typename?: 'Record', id: string, version: number } | null, error: { __typename?: 'MutationError', code: string, message: string } | null } };

export type SavePreferencesMutationVariables = Exact<{
  input: SearchPreferencesInput;
  version: Scalars['Int']['input'];
}>;


export type SavePreferencesMutation = { __typename?: 'Mutation', updateSearchPreferencesV2: { __typename?: 'MutationResult', record: { __typename?: 'Record', id: string, version: number } | null, error: { __typename?: 'MutationError', code: string, message: string } | null } };

export type StartSearchMutationVariables = Exact<{
  key: Scalars['String']['input'];
}>;


export type StartSearchMutation = { __typename?: 'Mutation', startSearch: { __typename?: 'MutationResult', record: { __typename?: 'Record', id: string, version: number } | null, error: { __typename?: 'MutationError', code: string, message: string } | null } };

export type CancelRunMutationVariables = Exact<{
  id: Scalars['String']['input'];
  version: Scalars['Int']['input'];
}>;


export type CancelRunMutation = { __typename?: 'Mutation', cancelRun: { __typename?: 'MutationResult', record: { __typename?: 'Record', id: string, version: number } | null, error: { __typename?: 'MutationError', code: string, message: string } | null } };

export type RetryRunMutationVariables = Exact<{
  id: Scalars['String']['input'];
  version: Scalars['Int']['input'];
}>;


export type RetryRunMutation = { __typename?: 'Mutation', retryRun: { __typename?: 'MutationResult', record: { __typename?: 'Record', id: string, version: number } | null, error: { __typename?: 'MutationError', code: string, message: string } | null } };
