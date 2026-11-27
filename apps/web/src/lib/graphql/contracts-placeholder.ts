// UI aliases derived from validated canonical GraphQL operations.
import type * as G from './generated/graphql';
export type DocumentLanguage = G.DocumentLanguage;
export type ApplicationStage = G.ApplicationStage;
export type VerificationStatus = string;
export type WorkMode = string;
export type QaGateStatus = string;
export type ApprovalStatus = string;
export type AgentRunStatus = string;
export const APPLICATION_STAGES = ['DISCOVERED', 'SHORTLISTED', 'CV_DRAFTING',
  'CV_APPROVED', 'READY_TO_APPLY', 'APPLIED_MANUALLY', 'INTERVIEWING', 'OFFER',
  'REJECTED', 'ARCHIVED'] as const satisfies readonly ApplicationStage[];
export type JobOpportunity = G.OpportunitiesQuery['opportunities'][number];
export type JobOpportunityDetail = NonNullable<G.OpportunityDetailQuery['opportunity']>;
export type SalaryRange = NonNullable<JobOpportunity['salary']>;
export type JobRequirement = JobOpportunityDetail['requirements'][number];
export type EvidenceCitation = G.ProfileScreenQuery['evidenceCitations'][number];
export type BaseCvDocument = G.ProfileScreenQuery['baseCvs'][number];
export type TailoredResumeVersion = G.TailoredResumesQuery['tailoredResumes'][number];
export type DiffSegment = TailoredResumeVersion['diffSegments'][number];
export type QaCheckItem = TailoredResumeVersion['factQaChecks'][number];
export type AgentRunRecord = G.AgentRunsQuery['agentRuns'][number];
export type AgentDagNode = AgentRunRecord['nodes'][number];
export type AgentLogEntry = AgentRunRecord['sanitizedLogs'][number];
export type DashboardSummary = G.DashboardSummaryQuery['dashboardSummary'];
export type MarketIntelligenceReport = G.MarketIntelligenceQuery['marketIntelligence'];
export type AiUsageSummary = G.AiUsageQuery['aiUsage'];

export interface UserSettings {
	readonly targetRoles: readonly string[];
	readonly regions: readonly string[];
	readonly workModes: readonly WorkMode[];
	readonly hybridCity: string;
	readonly scheduleTime: string;
	readonly timezone: string;
	readonly minFitScore: number;
	readonly autoDraftOptIn: boolean;
	readonly excludedSources: readonly string[];
	readonly dataRetentionDays: number;
}

export const DEFAULT_USER_SETTINGS: UserSettings = {
	targetRoles: [
		'Senior IT Project Manager',
		'Technical Program Manager',
		'Delivery Manager',
		'AI Project Manager',
		'Program Manager',
		'PMO',
		'Agile Delivery Lead'
	],
	regions: ['Brasil'],
	workModes: ['REMOTE', 'HYBRID'],
	hybridCity: 'Niterói - RJ',
	scheduleTime: '09:00',
	timezone: 'America/Sao_Paulo',
	minFitScore: 80,
	autoDraftOptIn: false,
	excludedSources: ['LinkedIn'],
	dataRetentionDays: 180
};

/**
 * Sanitizes untrusted external job description text by stripping HTML tags and script/style blocks.
 * Always render job descriptions as plain text, never via `{@html}`.
 */
export function sanitizeExternalText(raw: string): string {
	return raw
		.replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, '')
		.replace(/<style[\s\S]*?>[\s\S]*?<\/style>/gi, '')
		.replace(/<[^>]+>/g, ' ')
		.replace(/\s{2,}/g, ' ')
		.trim();
}
