<script lang="ts">
	import { onMount } from 'svelte';
	import { Cpu, RotateCcw, StopCircle, ArrowRight } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { AGENT_RUNS_QUERY, CANCEL_RUN_MUTATION, RETRY_RUN_MUTATION } from '$graphql/queries';
	import { toast } from '$stores/toast.svelte';
	import { agentsStatus } from '$stores/agents.svelte';
	import type { CancelRunMutation, RetryRunMutation } from '$graphql/generated/graphql';
	async function changeRun(run: AgentRunRecord, retry: boolean) {
		const result = await executeGraphQL<CancelRunMutation & RetryRunMutation, { id: string; version: number }>(retry ? RETRY_RUN_MUTATION : CANCEL_RUN_MUTATION, { id: run.runId, version: run.version });
		const value = retry ? result.data?.retryRun : result.data?.cancelRun;
		if (!result.ok || value?.error) toast.push(value?.error?.message ?? result.error ?? 'API_ERROR', 'error');
		await loadRuns();
	}
	import type { AgentRunRecord } from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { formatDateTime, formatNumber, formatUsd } from '$utils/formatters';
	import StatusBadge from '$components/StatusBadge.svelte';
	import LoadingSkeleton from '$components/LoadingSkeleton.svelte';
	import ErrorBanner from '$components/ErrorBanner.svelte';
	import EmptyState from '$components/EmptyState.svelte';

	const CANONICAL_DAG_NODES = [
		'Job Discovery',
		'Verification',
		'Deduplication',
		'Fit Scoring',
		'CV Architect',
		'Fact QA',
		'PDF Renderer',
		'Visual QA'
	] as const;

	let loading = $state(true);
	let error = $state<string | null>(null);
	let disconnected = $state(false);
	let correlationId = $state<string | null>(null);
	let runs = $state<AgentRunRecord[]>([]);
	let selectedRunId = $state<string | null>(null);

	async function loadRuns() {
		loading = true;
		error = null;
		disconnected = false;
		const res = await executeGraphQL<{ agentRuns: AgentRunRecord[] }>(AGENT_RUNS_QUERY);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			runs = res.data.agentRuns;
			agentsStatus.setActive(
				runs.filter((r) => r.status === 'PENDING' || r.status === 'RUNNING').length
			);
			selectedRunId = runs[0]?.runId ?? null;
		} else {
			runs = [];
			selectedRunId = null;
			disconnected = res.disconnected;
			error = res.error;
		}
		loading = false;
	}

	onMount(() => {
		loadRuns();
	});

	const selectedRun = $derived(runs.find((r) => r.runId === selectedRunId) ?? null);
</script>

<svelte:head>
	<title>{i18n.dict.agents.title} — {i18n.dict.app.name}</title>
</svelte:head>

<div class="flex flex-col gap-5">
	<div>
		<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight">
			{i18n.dict.agents.title}
		</h2>
		<p class="text-[13px] mt-0.5" style="color: var(--text-secondary);">
			{i18n.dict.agents.subtitle}
		</p>
	</div>

	{#if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={loadRuns}
		/>
	{/if}

	<!-- LangGraph StateGraph DAG Panel -->
	<section class="surface-card p-5 flex flex-col gap-3">
		<div class="flex items-center justify-between gap-2">
			<h3 class="text-[15px] font-semibold m-0">{i18n.dict.agents.dagTitle}</h3>
			<span class="font-mono-tech text-[11px]" style="color: var(--text-muted);">
				{selectedRun ? `run:${selectedRun.runId}` : 'IDLE'}
			</span>
		</div>

		<!-- svelte-ignore a11y_no_noninteractive_tabindex (Scrollable region requires keyboard access.) -->
		<div class="overflow-x-auto pb-2" tabindex="0" role="region" aria-label={i18n.dict.agents.dagTitle}>
			<div class="flex items-center gap-2 min-w-max">
				{#each CANONICAL_DAG_NODES as nodeLabel, idx (nodeLabel)}
					{@const liveNode = selectedRun?.nodes.find((n) => n.label === nodeLabel)}
					<div
						class="rounded-lg border px-3 py-2.5 min-w-[140px] flex flex-col gap-1"
						style="background-color: var(--bg-elevated); border-color: var(--border-subtle);"
					>
						<div class="flex items-center justify-between gap-2">
							<span class="text-[12px] font-semibold">{nodeLabel}</span>
							<StatusBadge
								tone={liveNode?.status === 'COMPLETED'
									? 'active'
									: liveNode?.status === 'RUNNING'
										? 'running'
										: liveNode?.status === 'FAILED'
											? 'closed'
											: 'unknown'}
								label={liveNode?.status ?? 'IDLE'}
								mono
							/>
						</div>
						<span class="font-mono-tech text-[11px] tabular-nums" style="color: var(--text-muted);">
							{liveNode?.modelUsed ?? '—'} · {liveNode?.latencyMs ? `${liveNode.latencyMs}ms` : '—'}
						</span>
						<span class="font-mono-tech text-[11px] tabular-nums" style="color: var(--text-muted);">
							{liveNode ? formatUsd(liveNode.estimatedCostUsd) : '$0.0000'}
						</span>
					</div>
					{#if idx < CANONICAL_DAG_NODES.length - 1}
						<ArrowRight size={14} strokeWidth={1.5} style="color: var(--text-muted);" aria-hidden="true" />
					{/if}
				{/each}
			</div>
		</div>
	</section>

	<!-- Runs Table + Sanitized Logs Split -->
	{#if loading}
		<div class="surface-card p-5">
			<LoadingSkeleton rows={4} height="36px" />
		</div>
	{:else if runs.length === 0}
		<EmptyState title={i18n.dict.agents.emptyTitle} description={i18n.dict.agents.emptyDesc}>
			{#snippet icon()}
				<Cpu size={20} strokeWidth={1.5} />
			{/snippet}
		</EmptyState>
	{:else}
		<div class="grid grid-cols-1 xl:grid-cols-12 gap-5">
			<section class="xl:col-span-7 surface-card overflow-x-auto">
				<header class="px-4 py-3 border-b" style="border-color: var(--border-subtle);">
					<h3 class="text-[14px] font-semibold m-0">{i18n.dict.agents.runsTitle}</h3>
				</header>
				<table class="w-full min-w-[600px] border-collapse text-left text-[12px]">
					<thead>
						<tr
							class="border-b text-[11px] uppercase"
							style="background-color: var(--bg-elevated); border-color: var(--border-subtle); color: var(--text-muted);"
						>
							<th class="px-3 py-2">Run ID</th>
							<th class="px-3 py-2">Workflow</th>
							<th class="px-3 py-2">Status</th>
							<th class="px-3 py-2 text-right">Tokens / Est. Cost</th>
							<th class="px-3 py-2 text-right">Actions</th>
						</tr>
					</thead>
					<tbody>
						{#each runs as run (run.runId)}
							<tr
								class="border-b last:border-b-0 cursor-pointer"
								style="border-color: var(--border-subtle);"
								onclick={() => (selectedRunId = run.runId)}
							>
								<td class="px-3 py-2.5 font-mono-tech">{run.runId}</td>
								<td class="px-3 py-2.5">
									<span class="font-medium block">{run.workflowName}</span>
									<span class="text-[11px]" style="color: var(--text-muted);">
										{formatDateTime(run.startedAt, i18n.locale)}
									</span>
								</td>
								<td class="px-3 py-2.5">
									<StatusBadge
										tone={run.status === 'COMPLETED'
											? 'active'
											: run.status === 'FAILED'
												? 'closed'
												: run.status === 'RUNNING'
													? 'running'
													: 'warning'}
										label={i18n.status(run.status)}
									/>
								</td>
								<td class="px-3 py-2.5 text-right font-mono-tech tabular-nums">
									{formatNumber(run.totalTokens, i18n.locale)} · {formatUsd(run.estimatedCostUsd)}
								</td>
								<td class="px-3 py-2.5 text-right">
									<div class="inline-flex gap-1">
										<button type="button" class="btn-secondary p-1" aria-label={i18n.dict.agents.retryCheckpoint} disabled={run.status !== 'FAILED'} onclick={() => changeRun(run, true)}>
											<RotateCcw size={13} strokeWidth={1.5} />
										</button>
										<button type="button" class="btn-danger p-1" aria-label={i18n.dict.agents.cancelRun} disabled={!['RUNNING', 'PENDING'].includes(run.status)} onclick={() => changeRun(run, false)}>
											<StopCircle size={13} strokeWidth={1.5} />
										</button>
									</div>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</section>

			<section class="xl:col-span-5 surface-card flex flex-col max-h-[420px] overflow-hidden">
				<header class="px-4 py-3 border-b shrink-0" style="border-color: var(--border-subtle);">
					<h3 class="text-[14px] font-semibold m-0">{i18n.dict.agents.logsTitle}</h3>
				</header>
				<div class="p-4 overflow-y-auto flex-1 font-mono-tech text-[11px] flex flex-col gap-1.5">
					{#if selectedRun && selectedRun.sanitizedLogs.length > 0}
						{#each selectedRun.sanitizedLogs as log, idx (idx)}
							<div>
								<span style="color: var(--text-muted);">[{log.timestamp}]</span>
								<span class="font-semibold"> [{log.level}]</span>
								<span> ({log.nodeId}) {log.message}</span>
							</div>
						{/each}
					{:else}
						<span style="color: var(--text-muted);">{i18n.dict.app.none}</span>
					{/if}
				</div>
			</section>
		</div>
	{/if}
</div>
