<script lang="ts">
 import { openResume } from "$graphql/http";
	import { onMount } from 'svelte';
	import { CheckCircle2, Download, FileDiff, ShieldCheck, Eye, Lock } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { RESUMES_QUERY, APPROVE_RESUME_MUTATION } from '$graphql/queries';
	import type {
		DocumentLanguage,
		EvidenceCitation,
		TailoredResumeVersion
	} from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { toast } from '$stores/toast.svelte';
	import { getOfficialCvFilename } from '$utils/formatters';
	import StatusBadge from '$components/StatusBadge.svelte';
	import LoadingSkeleton from '$components/LoadingSkeleton.svelte';
	import ErrorBanner from '$components/ErrorBanner.svelte';
	import EmptyState from '$components/EmptyState.svelte';

	let loading = $state(true);
	let error = $state<string | null>(null);
	let disconnected = $state(false);
	let correlationId = $state<string | null>(null);
	let versions = $state<TailoredResumeVersion[]>([]);
	let selectedId = $state<string | null>(null);
	let selectedLanguage = $state<DocumentLanguage>('PT');
	let activeEvidenceId = $state<string | null>(null);
	let activeMobilePane = $state<'base' | 'draft' | 'qa'>('draft');
	let approving = $state(false);

	async function loadVersions() {
		loading = true;
		error = null;
		disconnected = false;
		const res = await executeGraphQL<{ tailoredResumes: TailoredResumeVersion[] }>(RESUMES_QUERY);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			versions = res.data.tailoredResumes;
			if (versions.length > 0 && !selectedId) {
				selectedId = versions[0]?.id ?? null;
				selectedLanguage = versions[0]?.language ?? 'PT';
			}
		} else {
			versions = [];
			disconnected = res.disconnected;
			error = res.error;
		}
		loading = false;
	}

	onMount(() => {
		loadVersions();
	});

	const currentVersion = $derived(
		versions.find((v) => v.id === selectedId) ??
			versions.find((v) => v.language === selectedLanguage) ??
			null
	);

	const activeEvidence: EvidenceCitation | null = $derived(
		currentVersion?.evidenceMap.find((e) => e.id === activeEvidenceId) ?? null
	);

	const canApprove = $derived(
		currentVersion !== null &&
			currentVersion.factQaStatus === 'PASSED' &&
			currentVersion.visualQaStatus === 'PASSED' &&
			currentVersion.selectableTextVerified &&
			currentVersion.approvalStatus !== 'APPROVED'
	);

	const officialDownloadName = $derived(
		currentVersion?.officialFilename ?? getOfficialCvFilename(selectedLanguage)
	);

	async function approveCurrentVersion() {
		if (!currentVersion || !canApprove) return;
		approving = true;
		const res = await executeGraphQL<
			{ approveTailoredResume: { id: string; approvalStatus: 'APPROVED'; approvedAt: string } },
			{ resumeVersionId: string }
		>(APPROVE_RESUME_MUTATION, { resumeVersionId: currentVersion.id });
		approving = false;
		if (res.ok && res.data) {
			toast.push(i18n.dict.status.APPROVED, 'success');
			await loadVersions();
		} else {
			toast.push(
				res.disconnected ? i18n.dict.app.apiDisconnectedTitle : (res.error ?? 'Error'),
				'error'
			);
		}
	}
</script>

<svelte:head>
	<title>{i18n.dict.cvStudio.title} — {i18n.dict.app.name}</title>
</svelte:head>

<div class="flex flex-col gap-4">
	<div class="flex flex-wrap items-start justify-between gap-3">
		<div>
			<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight">
				{i18n.dict.cvStudio.title}
			</h2>
			<p class="text-[13px] mt-0.5" style="color: var(--text-secondary);">
				{i18n.dict.cvStudio.subtitle}
			</p>
		</div>

		<div class="flex flex-wrap items-center gap-2">
			<div class="inline-flex rounded-md border overflow-hidden" style="border-color: var(--border-strong);">
				<button
					type="button"
					class="px-3 py-1.5 text-[12px] font-semibold border-0 cursor-pointer"
					style={selectedLanguage === 'PT'
						? 'background-color: var(--accent-primary); color: var(--accent-text-on-fill);'
						: 'background-color: var(--bg-surface); color: var(--text-secondary);'}
					onclick={() => (selectedLanguage = 'PT')}
				>
					PT
				</button>
				<button
					type="button"
					class="px-3 py-1.5 text-[12px] font-semibold border-0 cursor-pointer"
					style={selectedLanguage === 'EN'
						? 'background-color: var(--accent-primary); color: var(--accent-text-on-fill);'
						: 'background-color: var(--bg-surface); color: var(--text-secondary);'}
					onclick={() => (selectedLanguage = 'EN')}
				>
					EN
				</button>
			</div>

			<span class="font-mono-tech text-[11px] px-2 py-1 rounded border" style="background-color: var(--bg-elevated); border-color: var(--border-subtle); color: var(--text-secondary);">
				{officialDownloadName}
			</span>
		</div>
	</div>

	{#if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={loadVersions}
		/>
	{/if}

	{#if loading}
		<div class="surface-card p-6">
			<LoadingSkeleton rows={6} height="32px" />
		</div>
	{:else if !currentVersion}
		<EmptyState
			title={i18n.dict.cvStudio.emptyTitle}
			description={i18n.dict.cvStudio.emptyDesc}
		>
			{#snippet icon()}
				<FileDiff size={20} strokeWidth={1.5} />
			{/snippet}
			{#snippet action()}
				<a href="/opportunities" class="btn-primary no-underline">
					{i18n.dict.nav.opportunities}
				</a>
				<a href="/resumes" class="btn-secondary no-underline">
					{i18n.dict.nav.resumes}
				</a>
			{/snippet}
		</EmptyState>
	{:else}
		<!-- Mobile/Tablet Pane Switcher (< 1280px) -->
		<div class="flex xl:hidden gap-2">
			<button
				type="button"
				class="btn-secondary flex-1 text-[12px]"
				onclick={() => (activeMobilePane = 'base')}
			>
				{i18n.dict.cvStudio.paneBase}
			</button>
			<button
				type="button"
				class="btn-secondary flex-1 text-[12px]"
				onclick={() => (activeMobilePane = 'draft')}
			>
				{i18n.dict.cvStudio.paneDraft}
			</button>
			<button
				type="button"
				class="btn-secondary flex-1 text-[12px]"
				onclick={() => (activeMobilePane = 'qa')}
			>
				{i18n.dict.cvStudio.paneQa}
			</button>
		</div>

		<!-- 3-Pane Side-by-Side Workbench (30% / 40% / 30% on Desktop, Independent Scroll) -->
		<div class="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
			<!-- Pane 1: Immutable Base CV (30% -> 4 cols) -->
			<section
				class="xl:col-span-4 surface-card flex flex-col max-h-[72dvh] overflow-hidden {activeMobilePane === 'base'
					? 'flex'
					: 'hidden xl:flex'}"
			>
				<header
					class="px-4 py-3 border-b flex items-center justify-between gap-2 shrink-0"
					style="background-color: var(--bg-elevated); border-color: var(--border-subtle);"
				>
					<h3 class="text-[13px] font-semibold m-0 flex items-center gap-1.5">
						<Lock size={14} strokeWidth={1.5} />
						{i18n.dict.cvStudio.paneBase}
					</h3>
					<StatusBadge tone="unknown" label={currentVersion.language} mono />
				</header>
				<div class="p-4 overflow-y-auto flex-1 flex flex-col gap-3">
					{#each currentVersion.diffSegments as seg (seg.id)}
						<div class="pb-3 border-b last:border-b-0" style="border-color: var(--border-subtle);">
							<p class="text-[11px] font-semibold uppercase tracking-wider m-0 mb-1" style="color: var(--text-muted);">
								{seg.section}
							</p>
							<p
								class="text-[13px] m-0 leading-relaxed rounded px-2 py-1"
								style={seg.status === 'REMOVED' || seg.status === 'MODIFIED'
									? 'background-color: var(--diff-removed-bg); color: var(--diff-removed-text);'
									: 'color: var(--text-primary);'}
							>
								{seg.baseText}
							</p>
						</div>
					{/each}
				</div>
			</section>

			<!-- Pane 2: Tailored Draft with Inline Diff + Clickable [EV-xxx] Tags (40% -> 5 cols) -->
			<section
				class="xl:col-span-5 surface-card flex flex-col max-h-[72dvh] overflow-hidden {activeMobilePane === 'draft'
					? 'flex'
					: 'hidden xl:flex'}"
			>
				<header
					class="px-4 py-3 border-b flex items-center justify-between gap-2 shrink-0"
					style="background-color: var(--bg-elevated); border-color: var(--border-subtle);"
				>
					<h3 class="text-[13px] font-semibold m-0">{i18n.dict.cvStudio.paneDraft}</h3>
					<span class="text-[11px] font-mono-tech" style="color: var(--text-muted);">
						v{currentVersion.versionNumber} · {currentVersion.company}
					</span>
				</header>
				<div class="p-4 overflow-y-auto flex-1 flex flex-col gap-3">
					{#each currentVersion.diffSegments as seg (seg.id)}
						<div class="pb-3 border-b last:border-b-0" style="border-color: var(--border-subtle);">
							<p class="text-[11px] font-semibold uppercase tracking-wider m-0 mb-1" style="color: var(--text-muted);">
								{seg.section}
							</p>
							<p
								class="text-[13px] m-0 leading-relaxed rounded px-2 py-1"
								style={seg.status === 'ADDED' || seg.status === 'MODIFIED'
									? 'background-color: var(--diff-added-bg); color: var(--diff-added-text);'
									: 'color: var(--text-primary);'}
							>
								{seg.tailoredText}
							</p>
							{#if seg.evidenceIds.length > 0}
								<div class="flex flex-wrap gap-1.5 mt-2">
									{#each seg.evidenceIds as evId (evId)}
										<button
											type="button"
											onclick={() => (activeEvidenceId = evId)}
											class="inline-flex items-center rounded px-2 py-0.5 text-[11px] font-mono-tech font-semibold border cursor-pointer"
											style="background-color: var(--evidence-chip-bg); color: var(--evidence-chip-text); border-color: var(--evidence-chip-border);"
										>
											[{evId}]
										</button>
									{/each}
								</div>
							{/if}
						</div>
					{/each}
				</div>
			</section>

			<!-- Pane 3: Fact QA, Visual QA, Evidence Inspector & Approval (30% -> 3 cols) -->
			<aside
				class="xl:col-span-3 surface-card flex flex-col max-h-[72dvh] overflow-hidden {activeMobilePane === 'qa'
					? 'flex'
					: 'hidden xl:flex'}"
			>
				<header
					class="px-4 py-3 border-b shrink-0"
					style="background-color: var(--bg-elevated); border-color: var(--border-subtle);"
				>
					<h3 class="text-[13px] font-semibold m-0">{i18n.dict.cvStudio.paneQa}</h3>
				</header>

				<div class="p-4 overflow-y-auto flex-1 flex flex-col gap-4">
					<!-- Fact QA -->
					<div class="flex flex-col gap-2">
						<div class="flex items-center justify-between gap-2">
							<span class="text-[12px] font-semibold flex items-center gap-1">
								<ShieldCheck size={14} strokeWidth={1.5} />
								{i18n.dict.cvStudio.factQaTitle}
							</span>
							<StatusBadge
								tone={currentVersion.factQaStatus === 'PASSED'
									? 'active'
									: currentVersion.factQaStatus === 'FAILED'
										? 'closed'
										: 'warning'}
								label={i18n.status(currentVersion.factQaStatus)}
							/>
						</div>
						{#each currentVersion.factQaChecks as check (check.id)}
							<div class="text-[12px] flex items-start justify-between gap-2" style="color: var(--text-secondary);">
								<span>{check.label}</span>
								<span class="font-mono-tech text-[11px]">{check.status}</span>
							</div>
						{/each}
					</div>

					<!-- Visual QA -->
					<div class="flex flex-col gap-2 pt-3 border-t" style="border-color: var(--border-subtle);">
						<div class="flex items-center justify-between gap-2">
							<span class="text-[12px] font-semibold flex items-center gap-1">
								<Eye size={14} strokeWidth={1.5} />
								{i18n.dict.cvStudio.visualQaTitle}
							</span>
							<StatusBadge
								tone={currentVersion.visualQaStatus === 'PASSED'
									? 'active'
									: currentVersion.visualQaStatus === 'FAILED'
										? 'closed'
										: 'warning'}
								label={i18n.status(currentVersion.visualQaStatus)}
							/>
						</div>
						<p class="text-[12px] m-0 tabular-nums" style="color: var(--text-secondary);">
							Pages: {currentVersion.pageCount} · Overflow: {currentVersion.overflowDetected ? 'Yes' : '0'} · Selectable Text: {currentVersion.selectableTextVerified ? 'OK' : 'Pending'}
						</p>
					</div>

					<!-- Evidence Inspector -->
					<div class="flex flex-col gap-2 pt-3 border-t" style="border-color: var(--border-subtle);">
						<span class="text-[12px] font-semibold">{i18n.dict.cvStudio.evidenceInspector}</span>
						{#if activeEvidence}
							<div class="surface-elevated p-3 flex flex-col gap-1.5 text-[12px]">
								<div class="flex items-center justify-between">
									<StatusBadge tone="evidence" label={`[${activeEvidence.id}]`} mono />
									<span class="font-mono-tech text-[11px]" style="color: var(--text-muted);">
										{activeEvidence.sourceLanguage} p.{activeEvidence.sourcePage}
									</span>
								</div>
								<p class="m-0">{activeEvidence.excerpt}</p>
							</div>
						{:else}
							<p class="text-[12px] m-0" style="color: var(--text-muted);">
								{i18n.dict.cvStudio.selectEvidenceHint}
							</p>
						{/if}
					</div>
				</div>

				<footer
					class="p-4 border-t flex flex-col gap-2 shrink-0"
					style="border-color: var(--border-subtle); background-color: var(--bg-elevated);"
				>
					{#if !canApprove && currentVersion.approvalStatus !== 'APPROVED'}
						<p class="text-[11px] m-0" style="color: var(--status-warning-text);">
							{i18n.dict.cvStudio.approvalBlockedHint}
						</p>
					{/if}
					<button type="button" class="btn-secondary w-full" onclick={() => openResume(currentVersion.id, officialDownloadName, true).catch(() => toast.push('PREVIEW_FAILED', 'error'))}>
						<Eye size={15} strokeWidth={1.5} /> {i18n.dict.cvStudio.previewPdf}
					</button>
					<button
						type="button"
						class="btn-primary w-full"
						disabled={!canApprove || approving}
						onclick={approveCurrentVersion}
					>
						<CheckCircle2 size={15} strokeWidth={1.5} />
						{i18n.dict.cvStudio.approveVersion}
					</button>
					<button type="button"
          onclick={() => openResume(currentVersion.id, officialDownloadName).catch(() => toast.push('DOWNLOAD_FAILED', 'error'))}
          disabled={currentVersion.approvalStatus !== 'APPROVED'}
						aria-disabled={currentVersion.approvalStatus !== 'APPROVED'}
						class="btn-secondary w-full no-underline {currentVersion.approvalStatus !== 'APPROVED'
							? 'pointer-events-none opacity-50'
							: ''}"
					>
						<Download size={15} strokeWidth={1.5} />
						{i18n.dict.cvStudio.downloadPdf}
					</button>
				</footer>
			</aside>
		</div>
	{/if}
</div>
