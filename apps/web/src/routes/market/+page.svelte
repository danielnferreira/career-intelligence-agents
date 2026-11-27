<script lang="ts">
	import { onMount } from 'svelte';
	import { BarChart3, Table2 } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { MARKET_INTELLIGENCE_QUERY } from '$graphql/queries';
	import type { MarketIntelligenceReport } from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { formatDateTime } from '$utils/formatters';
	import StatusBadge from '$components/StatusBadge.svelte';
	import LoadingSkeleton from '$components/LoadingSkeleton.svelte';
	import ErrorBanner from '$components/ErrorBanner.svelte';
	import EmptyState from '$components/EmptyState.svelte';

	let loading = $state(true);
	let error = $state<string | null>(null);
	let disconnected = $state(false);
	let correlationId = $state<string | null>(null);
	let report = $state<MarketIntelligenceReport | null>(null);
	let showTabular = $state(true);

	async function loadMarket() {
		loading = true;
		error = null;
		disconnected = false;
		const res = await executeGraphQL<{ marketIntelligence: MarketIntelligenceReport }>(
			MARKET_INTELLIGENCE_QUERY
		);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			report = res.data.marketIntelligence;
		} else {
			report = null;
			disconnected = res.disconnected;
			error = res.error;
		}
		loading = false;
	}

	onMount(() => {
		loadMarket();
	});
</script>

<svelte:head>
	<title>{i18n.dict.market.title} — {i18n.dict.app.name}</title>
</svelte:head>

<div class="flex flex-col gap-5">
	<div class="flex flex-wrap items-start justify-between gap-3">
		<div>
			<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight">
				{i18n.dict.market.title}
			</h2>
			<p class="text-[13px] mt-0.5" style="color: var(--text-secondary);">
				{i18n.dict.market.subtitle}
			</p>
		</div>
		<button type="button" class="btn-secondary" onclick={() => (showTabular = !showTabular)}>
			<Table2 size={14} strokeWidth={1.5} />
			{i18n.dict.market.toggleTable}
		</button>
	</div>

	{#if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={loadMarket}
		/>
	{/if}

	<!-- Methodology / Transparency Strip -->
	<section class="surface-elevated p-4 grid grid-cols-1 md:grid-cols-4 gap-4 text-[12px]">
		<div>
			<span class="block font-semibold" style="color: var(--text-muted);">{i18n.dict.market.sampleSize}</span>
			<span class="font-mono-tech text-[16px] font-bold tabular-nums">
				n = {report?.sampleSize ?? 0}
			</span>
		</div>
		<div>
			<span class="block font-semibold" style="color: var(--text-muted);">{i18n.dict.market.period}</span>
			<span class="tabular-nums">
				{report?.periodStart
					? `${formatDateTime(report.periodStart, i18n.locale)} – ${formatDateTime(report.periodEnd, i18n.locale)}`
					: '—'}
			</span>
		</div>
		<div>
			<span class="block font-semibold" style="color: var(--text-muted);">{i18n.dict.market.sources}</span>
			<span>{report && report.sources.length > 0 ? report.sources.join(', ') : '—'}</span>
		</div>
		<div>
			<span class="block font-semibold" style="color: var(--text-muted);">{i18n.dict.market.salaryDisclosure}</span>
			<span class="font-mono-tech tabular-nums">
				{report?.salaryDisclosureRatePct !== null && report?.salaryDisclosureRatePct !== undefined
					? `${report.salaryDisclosureRatePct.toFixed(1)}%`
					: '—'}
			</span>
		</div>
	</section>

	{#if loading}
		<div class="surface-card p-5">
			<LoadingSkeleton rows={5} height="32px" />
		</div>
	{:else if !report || report.sampleSize === 0}
		<EmptyState title={i18n.dict.market.emptyTitle} description={i18n.dict.market.emptyDesc}>
			{#snippet icon()}
				<BarChart3 size={20} strokeWidth={1.5} />
			{/snippet}
		</EmptyState>
	{:else}
		<div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
			<section class="surface-card p-5 flex flex-col gap-3">
				<h3 class="text-[15px] font-semibold m-0">{i18n.dict.market.skillsVsEvidence}</h3>
				<div class="overflow-x-auto">
					<table class="w-full border-collapse text-left text-[13px]">
						<thead>
							<tr class="border-b text-[11px] uppercase" style="border-color: var(--border-subtle); color: var(--text-muted);">
								<th class="py-2">Skill</th>
								<th class="py-2 text-right">Demand (n)</th>
								<th class="py-2 text-right">Evidence</th>
							</tr>
						</thead>
						<tbody>
							{#each report.skillCoverage as row (row.skill)}
								<tr class="border-b last:border-b-0" style="border-color: var(--border-subtle);">
									<td class="py-2 font-medium">{row.skill}</td>
									<td class="py-2 text-right font-mono-tech tabular-nums">{row.demandCount}</td>
									<td class="py-2 text-right">
										<StatusBadge
											tone={row.candidateHasEvidence ? 'active' : 'warning'}
											label={row.candidateHasEvidence ? 'Covered' : 'Gap'}
										/>
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</section>

			<section class="surface-card p-5 flex flex-col gap-3">
				<h3 class="text-[15px] font-semibold m-0">{i18n.dict.market.sourceHealth}</h3>
				<ul class="list-none p-0 m-0 flex flex-col gap-2 text-[13px]">
					{#each report.sourceHealth as src (src.source)}
						<li class="flex items-center justify-between gap-2 pb-2 border-b last:border-b-0" style="border-color: var(--border-subtle);">
							<span class="font-mono-tech">{src.source}</span>
							<span class="tabular-nums">{src.activeJobs} active</span>
							<StatusBadge tone={src.healthy === null ? 'unknown' : src.healthy ? 'active' : 'closed'} label={src.healthy === null ? i18n.dict.status.UNKNOWN : src.healthy ? i18n.dict.market.sourceHealthy : i18n.dict.market.sourceDegraded} />
						</li>
					{/each}
				</ul>

				<h4 class="text-[13px] font-semibold mt-2 mb-0">{i18n.dict.market.limitations}</h4>
				<ul class="list-disc pl-5 m-0 text-[12px]" style="color: var(--text-secondary);">
					{#each report.limitations as lim, idx (idx)}
						<li>{lim}</li>
					{/each}
				</ul>
			</section>
		</div>
	{/if}
</div>
