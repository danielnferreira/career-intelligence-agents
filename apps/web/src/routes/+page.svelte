<script lang="ts">
	import { onMount } from 'svelte';
	import { Activity, ArrowRight, Briefcase, CheckCircle2, FileCheck2, Send } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { DASHBOARD_QUERY } from '$graphql/queries';
	import type { DashboardSummary } from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import StatusBadge from '$components/StatusBadge.svelte';
	import LoadingSkeleton from '$components/LoadingSkeleton.svelte';
	import ErrorBanner from '$components/ErrorBanner.svelte';
	import EmptyState from '$components/EmptyState.svelte';

	let loading = $state(true);
	let error = $state<string | null>(null);
	let disconnected = $state(false);
	let correlationId = $state<string | null>(null);
	let summary = $state<DashboardSummary | null>(null);

	async function loadDashboard() {
		loading = true;
		error = null;
		disconnected = false;
		const res = await executeGraphQL<{ dashboardSummary: DashboardSummary }>(DASHBOARD_QUERY);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			summary = res.data.dashboardSummary;
		} else {
			summary = null;
			disconnected = res.disconnected;
			error = res.error;
		}
		loading = false;
	}

	onMount(() => {
		loadDashboard();
	});

	const kpis = $derived([
		{
			label: i18n.dict.dashboard.kpiActiveJobs,
			footnote: i18n.dict.dashboard.kpiActiveJobsFoot,
			value: summary ? String(summary.activeVerifiedJobs) : '—',
			href: '/opportunities?status=ACTIVE',
			icon: Briefcase
		},
		{
			label: i18n.dict.dashboard.kpiHighFit,
			footnote: i18n.dict.dashboard.kpiHighFitFoot,
			value: summary ? String(summary.highFitJobsCount) : '—',
			href: '/opportunities?minFit=80',
			icon: CheckCircle2
		},
		{
			label: i18n.dict.dashboard.kpiPendingCvs,
			footnote: i18n.dict.dashboard.kpiPendingCvsFoot,
			value: summary ? String(summary.cvsAwaitingReview) : '—',
			href: '/resumes?status=PENDING_REVIEW',
			icon: FileCheck2
		},
		{
			label: i18n.dict.dashboard.kpiManualApps,
			footnote: i18n.dict.dashboard.kpiManualAppsFoot,
			value: summary ? String(summary.manualApplicationsActive) : '—',
			href: '/kanban',
			icon: Send
		}
	]);
</script>

<svelte:head>
	<title>{i18n.dict.dashboard.title} — {i18n.dict.app.name}</title>
</svelte:head>

<section class="flex flex-col gap-5">
	<div class="flex flex-wrap items-start justify-between gap-3">
		<div>
			<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight m-0">
				{i18n.dict.dashboard.title}
			</h2>
			<p class="text-[13px] mt-0.5 m-0" style="color: var(--text-secondary);">
				{i18n.dict.dashboard.subtitle}
			</p>
		</div>
		<div class="flex items-center gap-2">
			<a href="/onboarding" class="btn-secondary no-underline">
				{i18n.dict.nav.onboarding}
			</a>
			<a href="/opportunities" class="btn-primary no-underline">
				{i18n.dict.dashboard.goToOpportunities}
				<ArrowRight size={14} strokeWidth={1.5} />
			</a>
		</div>
	</div>

	<!-- 4-Column KPI Strip (never displays fabricated numbers when disconnected) -->
	<div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
		{#each kpis as kpi (kpi.label)}
			{@const Icon = kpi.icon}
			<a href={kpi.href} class="surface-card p-4 no-underline flex flex-col gap-1.5">
				<div class="flex items-center justify-between gap-2">
					<span class="text-[12px] font-medium" style="color: var(--text-muted);">{kpi.label}</span>
					<Icon size={16} strokeWidth={1.5} style="color: var(--text-muted);" />
				</div>
				<p
					class="tabular-nums text-[28px] leading-[34px] font-bold m-0"
					style="color: var(--text-primary);"
				>
					{kpi.value}
				</p>
				<p class="text-[11px] m-0" style="color: var(--text-muted);">{kpi.footnote}</p>
			</a>
		{/each}
	</div>

	{#if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={loadDashboard}
		/>
	{/if}

	{#if loading}
		<div class="surface-card p-5">
			<LoadingSkeleton rows={4} height="36px" />
		</div>
	{:else if summary}
		<div class="grid grid-cols-1 lg:grid-cols-12 gap-4">
			<section class="lg:col-span-7 surface-card p-5 flex flex-col gap-3">
				<h3 class="text-[15px] font-semibold m-0">{i18n.dict.dashboard.priorityQueue}</h3>
				{#if summary.priorityOpportunities.length === 0}
					<EmptyState
						title={i18n.dict.dashboard.emptyJobsTitle}
						description={i18n.dict.dashboard.emptyJobsDesc}
					>
						{#snippet action()}
							<a href="/opportunities" class="btn-primary no-underline">
								{i18n.dict.dashboard.goToOpportunities}
							</a>
						{/snippet}
					</EmptyState>
				{:else}
					<ul class="list-none p-0 m-0 divide-y" style="border-color: var(--border-subtle);">
						{#each summary.priorityOpportunities as job (job.id)}
							<li class="flex items-center justify-between gap-3 py-3">
								<div class="min-w-0">
									<a
										href="/opportunities/{job.id}"
										class="block truncate text-[13px] font-semibold no-underline"
										style="color: var(--text-primary);"
									>
										{job.title}
									</a>
									<span class="text-[12px]" style="color: var(--text-muted);">
										{job.company} · {job.atsSource}
									</span>
								</div>
								<div class="flex items-center gap-2 shrink-0">
									<StatusBadge
										tone={job.verificationStatus === 'ACTIVE'
											? 'active'
											: job.verificationStatus === 'CLOSED'
												? 'closed'
												: 'unknown'}
										label={i18n.status(job.verificationStatus)}
									/>
									{#if job.fitScore !== null}
										<StatusBadge tone="evidence" label={`${job.fitScore}%`} mono />
									{/if}
								</div>
							</li>
						{/each}
					</ul>
				{/if}
			</section>

			<section class="lg:col-span-5 surface-card p-5 flex flex-col gap-3">
				<div class="flex items-center justify-between gap-2">
					<h3 class="text-[15px] font-semibold m-0">{i18n.dict.dashboard.activeRuns}</h3>
					<Activity size={16} strokeWidth={1.5} style="color: var(--text-muted);" />
				</div>
				{#if summary.activeRuns.length === 0}
					<EmptyState
						title={i18n.dict.dashboard.emptyRunsTitle}
						description={i18n.dict.dashboard.emptyRunsDesc}
					>
						{#snippet action()}
							<a href="/agents" class="btn-secondary no-underline">
								{i18n.dict.dashboard.goToAgents}
							</a>
						{/snippet}
					</EmptyState>
				{:else}
					<ul class="list-none p-0 m-0 flex flex-col gap-2">
						{#each summary.activeRuns as run (run.runId)}
							<li class="surface-elevated p-3 flex items-center justify-between gap-2">
								<div class="min-w-0">
									<p class="text-[13px] font-semibold m-0 truncate">{run.workflowName}</p>
									<p class="font-mono-tech text-[11px] m-0" style="color: var(--text-muted);">
										{run.runId}
									</p>
								</div>
								<StatusBadge
									tone={run.status === 'COMPLETED'
										? 'active'
										: run.status === 'FAILED'
											? 'closed'
											: run.status === 'RUNNING'
												? 'running'
												: 'unknown'}
									label={i18n.status(run.status)}
								/>
							</li>
						{/each}
					</ul>
				{/if}
			</section>
		</div>
	{/if}
</section>
