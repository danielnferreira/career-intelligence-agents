<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { ArrowLeft, ExternalLink, ShieldAlert, Sparkles } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { OPPORTUNITY_DETAIL_QUERY } from '$graphql/queries';
	import {
		sanitizeExternalText,
		type JobOpportunityDetail
	} from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { formatDateTime, formatSalary, toSafeHttpUrl } from '$utils/formatters';
	import StatusBadge from '$components/StatusBadge.svelte';
	import LoadingSkeleton from '$components/LoadingSkeleton.svelte';
	import ErrorBanner from '$components/ErrorBanner.svelte';
	import EmptyState from '$components/EmptyState.svelte';

	const jobId = $derived(page.params.id ?? '');

	let loading = $state(true);
	let error = $state<string | null>(null);
	let disconnected = $state(false);
	let correlationId = $state<string | null>(null);
	let job = $state<JobOpportunityDetail | null>(null);
	const safeExternalUrl = $derived(toSafeHttpUrl(job?.canonicalUrl));

	async function loadDetail() {
		loading = true;
		error = null;
		disconnected = false;
		const res = await executeGraphQL<{ opportunity: JobOpportunityDetail | null }, { id: string }>(
			OPPORTUNITY_DETAIL_QUERY,
			{ id: jobId }
		);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			job = res.data.opportunity;
		} else {
			job = null;
			disconnected = res.disconnected;
			error = res.error;
		}
		loading = false;
	}

	onMount(() => {
		loadDetail();
	});
</script>

<svelte:head>
	<title>{job ? job.title : i18n.dict.nav.opportunities} — {i18n.dict.app.name}</title>
</svelte:head>

<section class="flex flex-col gap-4">
	<a
		href="/opportunities"
		class="inline-flex items-center gap-1.5 text-[12px] font-semibold no-underline"
		style="color: var(--accent-link);"
	>
		<ArrowLeft size={14} strokeWidth={1.5} />
		{i18n.dict.jobDetail.backToList}
	</a>

	{#if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={loadDetail}
		/>
	{/if}

	{#if loading}
		<div class="surface-card p-5">
			<LoadingSkeleton rows={6} height="32px" />
		</div>
	{:else if !job}
		<EmptyState
			title={i18n.dict.jobDetail.notFoundTitle}
			description={i18n.dict.jobDetail.notFoundDesc}
		>
			{#snippet action()}
				<a href="/opportunities" class="btn-secondary no-underline">
					{i18n.dict.jobDetail.backToList}
				</a>
			{/snippet}
		</EmptyState>
	{:else}
		<div class="flex flex-wrap items-start justify-between gap-3">
			<div>
				<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight m-0">{job.title}</h2>
				<p class="text-[13px] mt-1 m-0" style="color: var(--text-secondary);">
					{job.company} · {job.location} ({i18n.status(job.workMode)}) ·
					{formatSalary(job.salary, i18n.locale)}
				</p>
			</div>
			<div class="flex flex-wrap items-center gap-2">
				{#if safeExternalUrl}
					<a
						href={safeExternalUrl}
						target="_blank"
						rel="noopener noreferrer"
						class="btn-secondary no-underline"
					>
						<ExternalLink size={14} strokeWidth={1.5} />
						{i18n.dict.jobDetail.openExternalAts}
					</a>
				{/if}
				<a href="/cv-studio?jobId={job.id}&lang=PT" class="btn-primary no-underline">
					<Sparkles size={14} strokeWidth={1.5} />
					{i18n.dict.jobDetail.generatePt}
				</a>
				<a href="/cv-studio?jobId={job.id}&lang=EN" class="btn-secondary no-underline">
					<Sparkles size={14} strokeWidth={1.5} />
					{i18n.dict.jobDetail.generateEn}
				</a>
			</div>
		</div>

		{#if job.promptInjectionFlagged}
			<div
				role="status"
				class="flex items-start gap-2 rounded-lg border px-4 py-3 text-[12px]"
				style="background-color: var(--status-warning-bg); border-color: var(--status-warning-border); color: var(--status-warning-text);"
			>
				<ShieldAlert size={16} strokeWidth={1.5} class="shrink-0 mt-0.5" />
				<span>{i18n.dict.jobDetail.promptInjectionWarning}</span>
			</div>
		{/if}

		<!-- 2-Column Split Pane (60% / 40% with Independent Scroll) -->
		<div class="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
			<div class="lg:col-span-7 flex flex-col gap-4">
				<article class="surface-card p-5 max-h-[65dvh] overflow-y-auto">
					<h3 class="text-[15px] font-semibold mt-0 mb-3">{i18n.dict.jobDetail.originalJd}</h3>
					<!-- Strictly sanitized plain text: NEVER {@html} on external job descriptions -->
					<p class="text-[13px] leading-relaxed whitespace-pre-wrap m-0" style="color: var(--text-secondary);">
						{sanitizeExternalText(job.sanitizedDescription)}
					</p>
				</article>

				<section class="surface-card p-5 flex flex-col gap-2">
					<h3 class="text-[15px] font-semibold m-0">{i18n.dict.jobDetail.verificationAudit}</h3>
					<div class="flex flex-wrap items-center gap-3 text-[12px]">
						<StatusBadge
							tone={job.verificationStatus === 'ACTIVE'
								? 'active'
								: job.verificationStatus === 'CLOSED'
									? 'closed'
									: 'unknown'}
							label={i18n.status(job.verificationStatus)}
						/>
						<span class="tabular-nums" style="color: var(--text-muted);">
							{formatDateTime(job.verifiedAt, i18n.locale)}
						</span>
						<span class="font-mono-tech" style="color: var(--text-muted);">
							ATS: {job.atsSource}
						</span>
					</div>
				</section>
			</div>

			<aside class="lg:col-span-5 flex flex-col gap-4">
				<section class="surface-card p-5 flex flex-col gap-3">
					<h3 class="text-[15px] font-semibold m-0">{i18n.dict.jobDetail.evidenceScore}</h3>
					<div class="grid grid-cols-2 gap-3">
						<div class="surface-elevated p-3">
							<span class="text-[11px] uppercase font-semibold" style="color: var(--text-muted);">
								{i18n.dict.opportunities.fitLabel}
							</span>
							<p class="tabular-nums text-[22px] font-bold m-0 mt-1">
								{job.fitScore !== null ? `${job.fitScore}%` : '—'}
							</p>
						</div>
						<div class="surface-elevated p-3">
							<span class="text-[11px] uppercase font-semibold" style="color: var(--text-muted);">
								{i18n.dict.opportunities.confidenceLabel}
							</span>
							<p class="tabular-nums text-[22px] font-bold m-0 mt-1">
								{job.confidenceScore !== null ? `${job.confidenceScore}%` : '—'}
							</p>
						</div>
					</div>

					{#if job.matchedEvidence.length > 0}
						<div>
							<p class="text-[12px] font-semibold m-0 mb-1.5">{i18n.dict.jobDetail.matchedEvidence}</p>
							<div class="flex flex-wrap gap-1.5">
								{#each job.matchedEvidence as ev (ev.id)}
									<StatusBadge tone="evidence" label={`[${ev.id}]`} mono />
								{/each}
							</div>
						</div>
					{/if}
				</section>

				{#if job.aiSummary}
					<section class="surface-card p-5">
						<h3 class="text-[15px] font-semibold mt-0 mb-2">{i18n.dict.jobDetail.aiSummary}</h3>
						<p class="text-[13px] m-0 leading-relaxed" style="color: var(--text-secondary);">
							{job.aiSummary}
						</p>
					</section>
				{/if}

				<section class="surface-card p-5 flex flex-col gap-3">
					<div>
						<h3 class="text-[14px] font-semibold mt-0 mb-1.5">{i18n.dict.jobDetail.mandatoryReqs}</h3>
						<ul class="list-disc pl-5 m-0 text-[13px]" style="color: var(--text-secondary);">
							{#each job.requirements.filter((r) => r.mandatory) as req (req.id)}
								<li>{req.text}</li>
							{/each}
						</ul>
					</div>
					<div>
						<h3 class="text-[14px] font-semibold mt-0 mb-1.5">{i18n.dict.jobDetail.desirableReqs}</h3>
						<ul class="list-disc pl-5 m-0 text-[13px]" style="color: var(--text-secondary);">
							{#each job.requirements.filter((r) => !r.mandatory) as req (req.id)}
								<li>{req.text}</li>
							{/each}
						</ul>
					</div>
					<div>
						<h3 class="text-[14px] font-semibold mt-0 mb-1.5" style="color: var(--status-warning-text);">
							{i18n.dict.jobDetail.honestGaps}
						</h3>
						<ul class="list-disc pl-5 m-0 text-[13px]" style="color: var(--text-secondary);">
							{#each job.gaps as gap (gap)}
								<li>{gap}</li>
							{/each}
						</ul>
					</div>
				</section>
			</aside>
		</div>
	{/if}
</section>
