<script lang="ts">
	import { onMount } from 'svelte';
	import { ShieldCheck } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import {
		OPPORTUNITIES_QUERY,
		CONFIRM_MANUAL_APPLICATION_MUTATION,
		UPDATE_APPLICATION_STAGE_MUTATION
	} from '$graphql/queries';
	import {
		APPLICATION_STAGES,
		type ApplicationStage,
		type JobOpportunity
	} from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { toast } from '$stores/toast.svelte';
	import { requiresManualSubmissionConfirmation } from '$utils/formatters';
	import ManualOnlyBanner from '$components/ManualOnlyBanner.svelte';
	import ErrorBanner from '$components/ErrorBanner.svelte';
	import LoadingSkeleton from '$components/LoadingSkeleton.svelte';
	import StatusBadge from '$components/StatusBadge.svelte';
	import Modal from '$components/Modal.svelte';

	let loading = $state(true);
	let error = $state<string | null>(null);
	let disconnected = $state(false);
	let correlationId = $state<string | null>(null);
	let items = $state<JobOpportunity[]>([]);

	// Explicit confirmation modal for APPLIED_MANUALLY (ZERO auto-apply!)
	let confirmModalJob = $state<JobOpportunity | null>(null);
	let externalUrl = $state('');
	let submittedAt = $state('');
	let resumeVersionId = $state('');
	let notes = $state('');
	let submitting = $state(false);

	async function loadBoard() {
		loading = true;
		error = null;
		disconnected = false;
		const res = await executeGraphQL<{ opportunities: JobOpportunity[] }>(OPPORTUNITIES_QUERY);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			items = res.data.opportunities;
		} else {
			items = [];
			disconnected = res.disconnected;
			error = res.error;
		}
		loading = false;
	}

	onMount(() => {
		loadBoard();
	});

	async function requestStageMove(job: JobOpportunity, targetStage: ApplicationStage) {
		if (requiresManualSubmissionConfirmation(targetStage)) {
			confirmModalJob = job;
			externalUrl = job.canonicalUrl ?? '';
			submittedAt = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
			resumeVersionId = '';
			notes = '';
			return;
		}
		const res = await executeGraphQL<
			{ updateApplicationStage: { id: string; stage: ApplicationStage } },
			{ jobId: string; stage: ApplicationStage }
		>(UPDATE_APPLICATION_STAGE_MUTATION, {
			jobId: job.id,
			stage: targetStage
		});

		if (res.ok && res.data) {
			items = items.map((item) => (item.id === job.id ? { ...item, stage: targetStage } : item));
			toast.push(`${job.title} -> ${i18n.dict.stages[targetStage]}`, 'success');
		} else {
			toast.push(
				res.disconnected ? i18n.dict.app.apiDisconnectedTitle : (res.error ?? 'Error'),
				'error'
			);
		}
	}

	async function submitManualConfirmation(event: SubmitEvent) {
		event.preventDefault();
		if (!confirmModalJob || !externalUrl.trim()) return;
		submitting = true;
		const res = await executeGraphQL<
			{ confirmManualApplication: { id: string; stage: ApplicationStage } },
			{
				input: {
					jobId: string;
					externalSubmissionUrl: string;
					submittedAtIso: string;
                    confirmed: boolean;
					attachedResumeVersionId: string | null;
					notes: string;
				};
			}
		>(CONFIRM_MANUAL_APPLICATION_MUTATION, {
			input: {
				jobId: confirmModalJob.id,
				externalSubmissionUrl: externalUrl.trim(),
				submittedAtIso: new Date(submittedAt).toISOString(),
                confirmed: true,
				attachedResumeVersionId: resumeVersionId.trim() || null,
				notes: notes.trim()
			}
		});
		submitting = false;

		if (res.ok) {
			const movedId = confirmModalJob.id;
			items = items.map((item) =>
				item.id === movedId ? { ...item, stage: 'APPLIED_MANUALLY' } : item
			);
			toast.push(i18n.dict.stages.APPLIED_MANUALLY, 'success');
			confirmModalJob = null;
		} else {
			toast.push(
				res.disconnected ? i18n.dict.app.apiDisconnectedTitle : (res.error ?? 'Error'),
				'error'
			);
		}
	}
</script>

<svelte:head>
	<title>{i18n.dict.kanban.title} — {i18n.dict.app.name}</title>
</svelte:head>

<div class="flex flex-col gap-4">
	<div>
		<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight">
			{i18n.dict.kanban.title}
		</h2>
		<p class="text-[13px] mt-0.5" style="color: var(--text-secondary);">
			{i18n.dict.kanban.subtitle}
		</p>
	</div>

	<ManualOnlyBanner />

	{#if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={loadBoard}
		/>
	{/if}

	<!-- Controlled Internal Horizontal Scroll Kanban Board (10 States) -->
	{#if loading}
		<div class="surface-card p-5">
			<LoadingSkeleton rows={4} height="48px" />
		</div>
	{:else}
		<!-- svelte-ignore a11y_no_noninteractive_tabindex (Scrollable region requires keyboard access.) -->
		<div class="overflow-x-auto pb-3" tabindex="0" role="region" aria-label={i18n.dict.kanban.title}>
			<div class="flex gap-3 min-w-max">
				{#each APPLICATION_STAGES as stage (stage)}
					{@const stageCards = items.filter((i) => i.stage === stage)}
					<section
						class="w-[260px] shrink-0 surface-elevated p-3 flex flex-col gap-2.5 max-h-[68dvh]"
					>
						<header class="flex items-center justify-between gap-2 pb-2 border-b" style="border-color: var(--border-subtle);">
							<h3 class="text-[12px] font-semibold uppercase tracking-wide m-0 truncate" title={i18n.dict.stages[stage]}>
								{i18n.dict.stages[stage]}
							</h3>
							<span class="font-mono-tech text-[11px] font-semibold tabular-nums" style="color: var(--text-muted);">
								{stageCards.length}
							</span>
						</header>

						<div class="flex-1 overflow-y-auto flex flex-col gap-2">
							{#if stageCards.length === 0}
								<p class="text-[12px] text-center py-6 m-0" style="color: var(--text-muted);">
									{i18n.dict.kanban.emptyColumn}
								</p>
							{:else}
								{#each stageCards as card (card.id)}
									<article class="surface-card p-3 flex flex-col gap-2">
										<a
											href="/opportunities/{card.id}"
											class="text-[13px] font-semibold no-underline leading-snug"
											style="color: var(--text-primary);"
										>
											{card.title}
										</a>
										<span class="text-[12px]" style="color: var(--text-muted);">{card.company}</span>
										<div class="flex items-center justify-between gap-2">
											<StatusBadge
												tone={card.verificationStatus === 'ACTIVE' ? 'active' : 'unknown'}
												label={card.fitScore !== null ? `Fit ${card.fitScore}%` : '—'}
												mono
											/>
											<select
												class="input-field py-1 px-1.5 text-[11px] w-auto max-w-[140px]"
												aria-label={i18n.dict.kanban.moveStage}
												value={card.stage}
												onchange={(e) =>
													requestStageMove(
														card,
														(e.currentTarget as HTMLSelectElement).value as ApplicationStage
													)}
											>
												{#each APPLICATION_STAGES as optStage (optStage)}
													<option value={optStage}>{i18n.dict.stages[optStage]}</option>
												{/each}
											</select>
										</div>
									</article>
								{/each}
							{/if}
						</div>
					</section>
				{/each}
			</div>
		</div>
	{/if}
</div>

<!-- Explicit Confirmation Modal for APPLIED_MANUALLY -->
<Modal
	open={confirmModalJob !== null}
	title={i18n.dict.kanban.confirmManualTitle}
	description={i18n.dict.kanban.confirmManualDesc}
	onClose={() => (confirmModalJob = null)}
>
	<form id="manual-apply-confirm-form" onsubmit={submitManualConfirmation} class="flex flex-col gap-3">
		<div class="flex flex-col gap-1">
			<label for="ma-url" class="text-[12px] font-medium">{i18n.dict.kanban.fieldExternalUrl}</label>
			<input id="ma-url" type="url" required class="input-field" bind:value={externalUrl} />
		</div>
		<div class="flex flex-col gap-1">
			<label for="ma-time" class="text-[12px] font-medium">{i18n.dict.kanban.fieldSubmittedAt}</label>
			<input id="ma-time" type="datetime-local" required class="input-field" bind:value={submittedAt} />
		</div>
		<div class="flex flex-col gap-1">
			<label for="ma-cv" class="text-[12px] font-medium">{i18n.dict.kanban.fieldResumeId}</label>
			<input id="ma-cv" type="text" class="input-field" bind:value={resumeVersionId} />
		</div>
		<div class="flex flex-col gap-1">
			<label for="ma-notes" class="text-[12px] font-medium">{i18n.dict.kanban.fieldNotes}</label>
			<textarea id="ma-notes" rows="3" class="input-field" bind:value={notes}></textarea>
		</div>
	</form>
	{#snippet footer()}
		<button type="button" class="btn-secondary" onclick={() => (confirmModalJob = null)}>
			{i18n.dict.app.cancel}
		</button>
		<button type="submit" form="manual-apply-confirm-form" class="btn-primary" disabled={submitting}>
			<ShieldCheck size={14} strokeWidth={1.5} />
			{i18n.dict.kanban.confirmManualSubmit}
		</button>
	{/snippet}
</Modal>
