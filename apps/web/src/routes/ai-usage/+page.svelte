<script lang="ts">
	import { onMount } from 'svelte';
	import { Coins, AlertTriangle, Power } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { AI_USAGE_QUERY } from '$graphql/queries';
	import type { AiUsageSummary } from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { formatNumber, formatUsd } from '$utils/formatters';
	import StatusBadge from '$components/StatusBadge.svelte';
	import LoadingSkeleton from '$components/LoadingSkeleton.svelte';
	import ErrorBanner from '$components/ErrorBanner.svelte';
	import EmptyState from '$components/EmptyState.svelte';

	let loading = $state(true);
	let error = $state<string | null>(null);
	let disconnected = $state(false);
	let correlationId = $state<string | null>(null);
	let usage = $state<AiUsageSummary | null>(null);

	async function loadUsage() {
		loading = true;
		error = null;
		disconnected = false;
		const res = await executeGraphQL<{ aiUsage: AiUsageSummary }>(AI_USAGE_QUERY);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			usage = res.data.aiUsage;
		} else {
			usage = null;
			disconnected = res.disconnected;
			error = res.error;
		}
		loading = false;
	}

	onMount(() => {
		loadUsage();
	});

	const budgetPct = $derived(
		usage && usage.estimatedSpendUsd !== null && usage.monthlyBudgetUsd !== null && usage.monthlyBudgetUsd > 0
			? Math.min(100, (usage.estimatedSpendUsd / usage.monthlyBudgetUsd) * 100)
			: 0
	);
</script>

<svelte:head>
	<title>{i18n.dict.aiUsage.title} — {i18n.dict.app.name}</title>
</svelte:head>

<div class="flex flex-col gap-5">
	<div>
		<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight">
			{i18n.dict.aiUsage.title}
		</h2>
		<p class="text-[13px] mt-0.5" style="color: var(--text-secondary);">
			{i18n.dict.aiUsage.subtitle}
		</p>
	</div>

	<!-- Mandatory Estimated vs Billed Cost Disclaimer -->
	<div
		class="flex items-start gap-3 rounded-lg border px-4 py-3 text-[13px]"
		style="background-color: var(--status-warning-bg); color: var(--status-warning-text); border-color: var(--status-warning-border);"
	>
		<AlertTriangle size={16} strokeWidth={1.5} class="mt-0.5 shrink-0" />
		<div>
			<p class="font-semibold m-0">{i18n.dict.aiUsage.disclaimerTitle}</p>
			<p class="m-0 opacity-90">{i18n.dict.aiUsage.disclaimerBody}</p>
		</div>
	</div>

	{#if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={loadUsage}
		/>
	{/if}

	<!-- Quotas & Kill-Switch Status Strip -->
	<section class="grid grid-cols-1 md:grid-cols-3 gap-4">
		<div class="surface-card p-4 flex flex-col gap-2">
			<span class="text-[12px] font-medium" style="color: var(--text-muted);">
				{i18n.dict.aiUsage.budgetProgress}
			</span>
			<p class="text-[22px] font-bold font-mono-tech tabular-nums m-0">
				{usage ? formatUsd(usage.estimatedSpendUsd) : '$0.0000'}
				<span class="text-[12px] font-normal" style="color: var(--text-muted);">
					/ {usage?.monthlyBudgetUsd != null ? formatUsd(usage.monthlyBudgetUsd) : '—'}
				</span>
			</p>
			<div class="h-2 w-full rounded-full overflow-hidden" style="background-color: var(--bg-subtle);">
				<div
					class="h-full"
					style="width: {budgetPct}%; background-color: {budgetPct >= 80
						? 'var(--chart-3)'
						: 'var(--chart-1)'};"
				></div>
			</div>
		</div>

		<div class="surface-card p-4 flex flex-col gap-2">
			<span class="text-[12px] font-medium flex items-center gap-1.5" style="color: var(--text-muted);">
				<Power size={14} strokeWidth={1.5} />
				{i18n.dict.aiUsage.killSwitch}
			</span>
			<div>
				<StatusBadge
					tone={usage?.killSwitchActive ? 'closed' : 'active'}
					label={usage?.killSwitchActive
						? i18n.dict.aiUsage.killSwitchActive
						: i18n.dict.aiUsage.killSwitchInactive}
				/>
			</div>
		</div>

		<div class="surface-card p-4 flex flex-col gap-2">
			<span class="text-[12px] font-medium" style="color: var(--text-muted);">
				{i18n.dict.aiUsage.quotaStatus}
			</span>
			<div>
				<StatusBadge
					tone={usage?.quotaStatus === 'EXCEEDED'
						? 'closed'
						: usage?.quotaStatus === 'WARNING'
							? 'warning'
							: 'unknown'}
					label={usage?.quotaStatus ?? 'UNKNOWN'}
					mono
				/>
			</div>
		</div>
	</section>

	{#if loading}
		<div class="surface-card p-5">
			<LoadingSkeleton rows={4} height="32px" />
		</div>
	{:else if !usage || (usage.byModel.length === 0 && usage.byAgent.length === 0)}
		<EmptyState title={i18n.dict.aiUsage.emptyTitle} description={i18n.dict.aiUsage.emptyDesc}>
			{#snippet icon()}
				<Coins size={20} strokeWidth={1.5} />
			{/snippet}
		</EmptyState>
	{:else}
		<div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
			<section class="surface-card p-5">
				<h3 class="text-[15px] font-semibold mt-0 mb-3">{i18n.dict.aiUsage.byModel}</h3>
				<div class="overflow-x-auto">
					<table class="w-full border-collapse text-left text-[12px]">
						<thead>
							<tr class="border-b uppercase text-[11px]" style="border-color: var(--border-subtle); color: var(--text-muted);">
								<th class="py-2">Model</th>
								<th class="py-2 text-right">Calls</th>
								<th class="py-2 text-right">Tokens</th>
								<th class="py-2 text-right">Est. USD</th>
							</tr>
						</thead>
						<tbody>
							{#each usage.byModel as m (m.model)}
								<tr class="border-b last:border-b-0" style="border-color: var(--border-subtle);">
									<td class="py-2 font-mono-tech">{m.model}</td>
									<td class="py-2 text-right tabular-nums">{formatNumber(m.calls, i18n.locale)}</td>
									<td class="py-2 text-right tabular-nums">
										{formatNumber(m.inputTokens + m.outputTokens, i18n.locale)}
									</td>
									<td class="py-2 text-right font-mono-tech tabular-nums">
										{formatUsd(m.estimatedCostUsd)}
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</section>

			<section class="surface-card p-5">
				<h3 class="text-[15px] font-semibold mt-0 mb-3">{i18n.dict.aiUsage.byAgent}</h3>
				<div class="overflow-x-auto">
					<table class="w-full border-collapse text-left text-[12px]">
						<thead>
							<tr class="border-b uppercase text-[11px]" style="border-color: var(--border-subtle); color: var(--text-muted);">
								<th class="py-2">Agent / Workflow</th>
								<th class="py-2 text-right">Runs</th>
								<th class="py-2 text-right">Tokens</th>
								<th class="py-2 text-right">Est. USD</th>
							</tr>
						</thead>
						<tbody>
							{#each usage.byAgent as a (a.agentName)}
								<tr class="border-b last:border-b-0" style="border-color: var(--border-subtle);">
									<td class="py-2 font-medium">{a.agentName}</td>
									<td class="py-2 text-right tabular-nums">{formatNumber(a.runs, i18n.locale)}</td>
									<td class="py-2 text-right tabular-nums">{formatNumber(a.totalTokens, i18n.locale)}</td>
									<td class="py-2 text-right font-mono-tech tabular-nums">
										{formatUsd(a.estimatedCostUsd)}
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</section>
		</div>
	{/if}
</div>
