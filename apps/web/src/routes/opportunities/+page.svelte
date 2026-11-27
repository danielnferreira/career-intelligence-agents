<script lang="ts">
	import { onMount } from 'svelte';
	import {
		AlertTriangle,
		Briefcase,
		CheckCircle2,
		ChevronDown,
		ChevronUp,
		ExternalLink,
		FileText,
		Loader2,
		MapPin,
		Plus,
		Search,
		ShieldAlert,
		SlidersHorizontal,
		Sparkles,
		Target,
		X
	} from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { loadAccount, savePreferences } from '$graphql/account';
	import { auth } from '$stores/auth.svelte';
	import { agentsStatus } from '$stores/agents.svelte';
	import { signInGoogle } from '$lib/auth/firebase';
	import {
		AGENT_RUNS_QUERY,
		IMPORT_MANUAL_OPPORTUNITY_MUTATION,
		OPPORTUNITIES_QUERY,
		OPPORTUNITY_DETAIL_QUERY,
		START_SEARCH_MUTATION,
		TRIGGER_CV_ADAPTATION_MUTATION
	} from '$graphql/queries';
	import type { SearchPreferencesInput, StartSearchMutation } from '$graphql/generated/graphql';
	import {
		DEFAULT_USER_SETTINGS,
		sanitizeExternalText,
		type AgentRunRecord,
		type DocumentLanguage,
		type JobOpportunity,
		type JobOpportunityDetail,
		type VerificationStatus,
		type WorkMode
	} from '$graphql/contracts-placeholder';
	import { i18n, interpolate } from '$i18n/index.svelte';
	import { toast } from '$stores/toast.svelte';
	import { formatDateTime, formatSalary, toSafeHttpUrl } from '$utils/formatters';
	import StatusBadge from '$components/StatusBadge.svelte';
	import LoadingSkeleton from '$components/LoadingSkeleton.svelte';
	import ErrorBanner from '$components/ErrorBanner.svelte';
	import EmptyState from '$components/EmptyState.svelte';
	import Modal from '$components/Modal.svelte';

	// Opportunities list state
	let loading = $state(true);
	let error = $state<string | null>(null);
	let disconnected = $state(false);
	let correlationId = $state<string | null>(null);
	let jobs = $state<JobOpportunity[]>([]);

	// Proactive search & criteria state
	const WORK_MODE_OPTIONS = ['remote', 'hybrid', 'onsite'] as const;
	type CanonicalWorkMode = (typeof WORK_MODE_OPTIONS)[number];

	function normalizeWorkModes(raw: readonly string[] | null | undefined): CanonicalWorkMode[] {
		const valid = (raw ?? [])
			.map((m) => m.trim().toLowerCase().replace('-', ''))
			.filter((m): m is CanonicalWorkMode =>
				(WORK_MODE_OPTIONS as readonly string[]).includes(m)
			);
		return valid.length > 0 ? Array.from(new Set(valid)) : ['remote', 'hybrid'];
	}

	function workModeLabel(mode: CanonicalWorkMode): string {
		if (mode === 'remote') return i18n.dict.opportunities.workModeRemote;
		if (mode === 'hybrid') return i18n.dict.opportunities.workModeHybrid;
		return i18n.dict.opportunities.workModeOnsite;
	}

	let preferencesVersion = $state(0);
	let savedPreferences = $state<SearchPreferencesInput>({});
	let activeRoles = $state<string[]>([...DEFAULT_USER_SETTINGS.targetRoles]);
	let activeRegion = $state<string>(DEFAULT_USER_SETTINGS.regions[0] ?? 'Brasil');
	let activeModalities = $state<CanonicalWorkMode[]>(
		normalizeWorkModes(DEFAULT_USER_SETTINGS.workModes)
	);
	let activeHybridCity = $state<string>(DEFAULT_USER_SETTINGS.hybridCity);
	let activeMinFit = $state<number>(DEFAULT_USER_SETTINGS.minFitScore);

	// Collapsible criteria editor
	let criteriaEditorOpen = $state(false);
	let editRolesText = $state(DEFAULT_USER_SETTINGS.targetRoles.join('\n'));
	let editModalities = $state<CanonicalWorkMode[]>(
		normalizeWorkModes(DEFAULT_USER_SETTINGS.workModes)
	);
	let editHybridCity = $state(DEFAULT_USER_SETTINGS.hybridCity);
	let editMinFit = $state(DEFAULT_USER_SETTINGS.minFitScore);
	let criteriaDirty = $state(false);
	let savingCriteria = $state(false);

	// Discovery run tracking & polling
	let startingSearch = $state(false);
	let activeRuns = $state<AgentRunRecord[]>([]);
	let pollTimer: ReturnType<typeof setInterval> | null = null;
	let gracePollCount = 0;

	// Filters
	let searchQuery = $state('');
	let statusFilter = $state<VerificationStatus | 'ALL'>('ALL');
	let workModeFilter = $state<WorkMode | 'ALL'>('ALL');
	let minFitFilter = $state(0);
	let hasSalaryOnly = $state(false);

	// Master-detail inspector state
	let selectedJobId = $state<string | null>(null);
	let selectedDetail = $state<JobOpportunityDetail | null>(null);
	let detailLoading = $state(false);
	let detailError = $state<string | null>(null);
	let detailRequestSeq = 0;
	let adaptingLang = $state<DocumentLanguage | null>(null);

	// Manual Import Modal
	let importOpen = $state(false);
	let manualUrl = $state('');
	let manualTitle = $state('');
	let manualCompany = $state('');
	let manualJd = $state('');
	let importing = $state(false);

	function isActiveSearchOrMatchRun(run: AgentRunRecord): boolean {
		const statusActive = run.status === 'PENDING' || run.status === 'RUNNING';
		if (!statusActive) return false;
		const wf = run.workflowName.toLowerCase();
		return wf.includes('search') || wf.includes('discover') || wf.includes('match');
	}

	const liveSearchRuns = $derived(activeRuns.filter(isActiveSearchOrMatchRun));
	const isDiscoveryRunning = $derived(liveSearchRuns.length > 0 || startingSearch);

	const selectedSummaryJob = $derived(jobs.find((j) => j.id === selectedJobId) ?? null);
	const inspectorFitScore = $derived(selectedDetail?.fitScore ?? selectedSummaryJob?.fitScore ?? null);
	const inspectorConfScore = $derived(
		selectedDetail?.confidenceScore ?? selectedSummaryJob?.confidenceScore ?? null
	);
	const inspectorSafeUrl = $derived(
		toSafeHttpUrl(selectedDetail?.canonicalUrl ?? selectedSummaryJob?.canonicalUrl)
	);
	const inspectorMatchedReqs = $derived(
		(selectedDetail?.requirements ?? []).filter((r) => !r.isGap)
	);
	const inspectorGapReqs = $derived((selectedDetail?.requirements ?? []).filter((r) => r.isGap));
	const inspectorCombinedGaps = $derived.by(() => {
		const set = new Set<string>();
		for (const req of inspectorGapReqs) {
			if (req.text.trim()) set.add(req.text.trim());
		}
		for (const gap of selectedDetail?.gaps ?? []) {
			if (gap.trim()) set.add(gap.trim());
		}
		return Array.from(set);
	});

	function formatRegionSummary(): string {
		const isBrazil =
			activeRegion.trim().toLowerCase() === 'br' ||
			activeRegion.trim().toLowerCase().includes('brasil') ||
			activeRegion.trim().toLowerCase().includes('brazil');
		const base = isBrazil ? i18n.dict.opportunities.criteriaBrazilScope : activeRegion;
		const cityPart = activeHybridCity.trim() ? ` · ${activeHybridCity.trim()}` : '';
		return `${base}${cityPart}`;
	}

	const BRAZIL_LOCATION_RE =
		/\b(brazil|brasil|s[aã]o paulo|rio de janeiro|niter[oó]i|belo horizonte|curitiba|porto alegre|recife|florian[oó]polis|campinas|bras[ií]lia|salvador|fortaleza)\b|(?:,\s*|\()br\b/i;

	function isExplicitBrazilLocation(location: string | null | undefined): boolean {
		if (!location) return false;
		return BRAZIL_LOCATION_RE.test(location);
	}

	function formatJobLocation(location: string | null | undefined, workMode: string | null | undefined): string {
		const trimmed = (location ?? '').trim();
		if (!trimmed || /^(worldwide|global|anywhere|remote)$/i.test(trimmed)) {
			return workMode?.toUpperCase() === 'REMOTE' || !trimmed
				? i18n.dict.opportunities.locationRemoteBrazilOpen
				: trimmed;
		}
		return trimmed;
	}

	function toggleEditModality(mode: CanonicalWorkMode) {
		const exists = editModalities.includes(mode);
		if (exists) {
			if (editModalities.length <= 1) return; // Keep at least one work mode active
			editModalities = editModalities.filter((m) => m !== mode);
		} else {
			editModalities = WORK_MODE_OPTIONS.filter(
				(m) => m === mode || editModalities.includes(m)
			);
		}
		criteriaDirty = true;
	}

	function stopPolling() {
		if (pollTimer !== null) {
			clearInterval(pollTimer);
			pollTimer = null;
		}
		gracePollCount = 0;
	}

	function startPolling(withGrace = false) {
		if (withGrace) gracePollCount = 3;
		if (pollTimer !== null) return;
		pollTimer = setInterval(async () => {
			await refreshRunsAndJobs(true);
		}, 4000);
	}

	async function loadOpportunities(silent = false) {
		if (!silent) {
			loading = true;
			error = null;
			disconnected = false;
		}
		const res = await executeGraphQL<{ opportunities: JobOpportunity[] }>(OPPORTUNITIES_QUERY);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			jobs = res.data.opportunities;
			if (selectedJobId && !jobs.some((j) => j.id === selectedJobId)) {
				selectedJobId = null;
				selectedDetail = null;
			}
		} else if (!silent) {
			jobs = [];
			disconnected = res.disconnected;
			error = res.error;
		}
		if (!silent) {
			loading = false;
		}
	}

	async function refreshRunsAndJobs(fromPoll = false) {
		const res = await executeGraphQL<{ agentRuns: AgentRunRecord[] }>(AGENT_RUNS_QUERY);
		if (res.ok && res.data) {
			activeRuns = res.data.agentRuns;
			const liveAll = activeRuns.filter(
				(r) => r.status === 'PENDING' || r.status === 'RUNNING'
			).length;
			agentsStatus.setActive(liveAll);
			const hasLive = activeRuns.some(isActiveSearchOrMatchRun);
			if (fromPoll) {
				await loadOpportunities(true);
				if (selectedJobId) {
					await loadJobDetail(selectedJobId, true);
				}
			}
			if (hasLive) {
				gracePollCount = 0;
				startPolling(false);
			} else if (gracePollCount > 0) {
				gracePollCount -= 1;
				if (gracePollCount === 0) stopPolling();
			} else {
				stopPolling();
			}
		} else if (fromPoll) {
			stopPolling();
		}
	}

	async function loadPreferencesSilently() {
		try {
			const account = await loadAccount();
			preferencesVersion = account.preferences?.version ?? 0;
			const prefs = account.preferences?.preferencesData;
			if (prefs) {
				const { __typename: _, ...input } = prefs;
				savedPreferences = input;
				if (prefs.roles.length > 0) {
					activeRoles = [...prefs.roles];
					editRolesText = prefs.roles.join('\n');
				}
				if (prefs.region) activeRegion = prefs.region;
				if (prefs.modalities.length > 0) {
					const normalized = normalizeWorkModes(prefs.modalities);
					activeModalities = normalized;
					editModalities = [...normalized];
				}
				if (prefs.hybridCity) {
					activeHybridCity = prefs.hybridCity;
					editHybridCity = prefs.hybridCity;
				}
				if (typeof prefs.minimumMatch === 'number') {
					activeMinFit = prefs.minimumMatch;
					editMinFit = prefs.minimumMatch;
				}
			}
		} catch {
			// Silently fall back to defaults when unauthenticated or disconnected
		}
	}

	async function persistEditedCriteria(): Promise<boolean> {
		const parsedRoles = editRolesText
			.split('\n')
			.map((v) => v.trim())
			.filter(Boolean);
		const nextRoles = parsedRoles.length > 0 ? parsedRoles : activeRoles;
		const nextModalities =
			editModalities.length > 0 ? [...editModalities] : [...activeModalities];
		const nextCity = editHybridCity.trim() || activeHybridCity;
		const nextMinFit = Number(editMinFit) || activeMinFit;

		savingCriteria = true;
		try {
			const input: SearchPreferencesInput = {
				...savedPreferences,
				roles: nextRoles,
				modalities: nextModalities,
				hybridCity: nextCity,
				minimumMatch: nextMinFit
			};
			const saved = await savePreferences(input, preferencesVersion);
			preferencesVersion = saved.version;
			savedPreferences = input;
			activeRoles = nextRoles;
			activeModalities = nextModalities;
			activeHybridCity = nextCity;
			activeMinFit = nextMinFit;
			criteriaDirty = false;
			criteriaEditorOpen = false;
			return true;
		} catch (cause) {
			toast.push(cause instanceof Error ? cause.message : 'SAVE_FAILED', 'error');
			return false;
		} finally {
			savingCriteria = false;
		}
	}

	async function startSearch(saveFirst = false) {
		if (saveFirst || criteriaDirty) {
			const savedOk = await persistEditedCriteria();
			if (!savedOk) return;
		}
		startingSearch = true;
		try {
			const result = await executeGraphQL<StartSearchMutation, { key: string }>(
				START_SEARCH_MUTATION,
				{ key: crypto.randomUUID() }
			);
			const value = result.data?.startSearch;
			if (!result.ok || value?.error) {
				toast.push(value?.error?.message ?? result.error ?? 'API_ERROR', 'error');
			} else {
				toast.push(
					saveFirst ? i18n.dict.opportunities.criteriaSaved : i18n.dict.opportunities.searchQueued,
					'info'
				);
				startPolling(true);
				await refreshRunsAndJobs(false);
			}
		} finally {
			startingSearch = false;
		}
	}

	async function loadJobDetail(jobId: string, silent = false) {
		const seq = ++detailRequestSeq;
		if (!silent) {
			detailLoading = true;
			detailError = null;
		}
		const res = await executeGraphQL<{ opportunity: JobOpportunityDetail | null }, { id: string }>(
			OPPORTUNITY_DETAIL_QUERY,
			{ id: jobId }
		);
		if (seq !== detailRequestSeq) return;
		if (res.ok && res.data) {
			selectedDetail = res.data.opportunity;
			detailError = null;
		} else if (!silent) {
			selectedDetail = null;
			detailError = res.disconnected
				? i18n.dict.app.apiDisconnectedTitle
				: (res.error ?? 'API_ERROR');
		}
		if (!silent) {
			detailLoading = false;
		}
	}

	function selectJob(job: JobOpportunity) {
		selectedJobId = job.id;
		selectedDetail = null;
		void loadJobDetail(job.id);
	}

	function closeInspector() {
		selectedJobId = null;
		selectedDetail = null;
		detailError = null;
	}

	let wasAuthenticated = false;
	$effect(() => {
		const isAuth = auth.isAuthenticated;
		if (isAuth && !wasAuthenticated) {
			wasAuthenticated = true;
			void loadOpportunities(false);
			void loadPreferencesSilently();
			void refreshRunsAndJobs(false);
		} else if (!isAuth) {
			wasAuthenticated = false;
		}
	});

	async function handleSignInFromBanner() {
		try {
			await signInGoogle();
		} catch (cause) {
			toast.push(cause instanceof Error ? cause.message : 'AUTH_FAILED', 'error');
		}
	}

	onMount(() => {
		void loadOpportunities();
		void loadPreferencesSilently();
		void refreshRunsAndJobs(false);
		return () => {
			stopPolling();
		};
	});

	const filteredJobs = $derived(
		jobs.filter((job) => {
			if (statusFilter !== 'ALL' && job.verificationStatus !== statusFilter) return false;
			if (workModeFilter !== 'ALL' && job.workMode !== workModeFilter) return false;
			if (minFitFilter > 0 && (job.fitScore ?? 0) < minFitFilter) return false;
			if (hasSalaryOnly && !job.salary?.disclosed) return false;
			if (searchQuery.trim()) {
				const q = searchQuery.trim().toLowerCase();
				return (
					job.title.toLowerCase().includes(q) ||
					(job.company ?? '').toLowerCase().includes(q) ||
					(job.location ?? '').toLowerCase().includes(q)
				);
			}
			return true;
		})
	);

	async function handleManualImport(event: SubmitEvent) {
		event.preventDefault();
		importing = true;
		const res = await executeGraphQL<
			{ importManualOpportunity: { id: string; title: string } },
			{ url: string; rawDescription: string; title: string; company: string }
		>(IMPORT_MANUAL_OPPORTUNITY_MUTATION, {
			url: manualUrl.trim(),
			rawDescription: sanitizeExternalText(manualJd),
			title: manualTitle.trim(),
			company: manualCompany.trim()
		});
		importing = false;
		if (res.ok) {
			toast.push(i18n.dict.opportunities.importSubmit, 'success');
			importOpen = false;
			manualUrl = '';
			manualTitle = '';
			manualCompany = '';
			manualJd = '';
			await loadOpportunities();
		} else {
			toast.push(
				res.disconnected ? i18n.dict.app.apiDisconnectedTitle : (res.error ?? 'Error'),
				'error'
			);
		}
	}

	async function triggerCv(jobId: string, language: DocumentLanguage) {
		adaptingLang = language;
		try {
			const res = await executeGraphQL<
				{ triggerCvAdaptation: { runId: string; status: string } },
				{ jobId: string; language: DocumentLanguage }
			>(TRIGGER_CV_ADAPTATION_MUTATION, { jobId, language });
			if (res.ok && res.data) {
				toast.push(`Run ${res.data.triggerCvAdaptation.runId}`, 'success');
			} else {
				toast.push(
					res.disconnected ? i18n.dict.app.apiDisconnectedTitle : (res.error ?? 'Error'),
					'error'
				);
			}
		} finally {
			adaptingLang = null;
		}
	}

	function handleWindowKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape' && selectedJobId && !importOpen) {
			closeInspector();
		}
	}
</script>

<svelte:window onkeydown={handleWindowKeydown} />

<svelte:head>
	<title>{i18n.dict.opportunities.title} — {i18n.dict.app.name}</title>
</svelte:head>

<section class="flex flex-col gap-4">
	<!-- Hero Header: Proactive Search First -->
	<div class="flex flex-wrap items-start justify-between gap-3">
		<div>
			<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight m-0">
				{i18n.dict.opportunities.title}
			</h2>
			<p class="text-[13px] mt-0.5 m-0" style="color: var(--text-secondary);">
				{i18n.dict.opportunities.subtitle}
			</p>
		</div>
		<div class="flex flex-wrap items-center gap-2">
			<button
				type="button"
				class="btn-primary"
				disabled={startingSearch || savingCriteria}
				onclick={() => startSearch(false)}
			>
				{#if startingSearch}
					<Loader2 size={15} strokeWidth={1.75} class="animate-spin" aria-hidden="true" />
				{:else}
					<Sparkles size={15} strokeWidth={1.75} aria-hidden="true" />
				{/if}
				{i18n.dict.opportunities.startSearch}
			</button>
			<button type="button" class="btn-secondary" onclick={() => (importOpen = true)}>
				<Plus size={15} strokeWidth={1.5} aria-hidden="true" />
				{i18n.dict.opportunities.importManual}
			</button>
		</div>
	</div>

	<!-- Proactive Discovery Command Panel -->
	<section
		aria-label={i18n.dict.opportunities.criteriaTitle}
		class="surface-card p-4 flex flex-col gap-3"
	>
		<div class="flex flex-wrap items-center justify-between gap-2">
			<div class="flex items-center gap-2">
				<Target size={16} strokeWidth={1.75} style="color: var(--accent-link);" aria-hidden="true" />
				<h3 class="text-[14px] font-semibold m-0">{i18n.dict.opportunities.criteriaTitle}</h3>
			</div>
			<button
				type="button"
				class="btn-secondary text-[12px] py-1 px-2.5"
				aria-expanded={criteriaEditorOpen}
				aria-controls="criteria-editor-panel"
				onclick={() => (criteriaEditorOpen = !criteriaEditorOpen)}
			>
				<SlidersHorizontal size={13} strokeWidth={1.5} aria-hidden="true" />
				{i18n.dict.opportunities.adjustCriteria}
				{#if criteriaEditorOpen}
					<ChevronUp size={13} strokeWidth={1.5} aria-hidden="true" />
				{:else}
					<ChevronDown size={13} strokeWidth={1.5} aria-hidden="true" />
				{/if}
			</button>
		</div>

		<!-- Active Criteria Summary -->
		<div class="flex flex-col gap-2.5">
			<div class="flex flex-wrap items-center gap-1.5">
				<span class="text-[11px] font-semibold uppercase tracking-wide mr-1" style="color: var(--text-muted);">
					{i18n.dict.opportunities.criteriaTargetRoles}:
				</span>
				{#each activeRoles as role (role)}
					<span
						class="inline-flex items-center rounded-full border px-2.5 py-0.5 text-[12px] font-medium"
						style="background-color: var(--bg-elevated); border-color: var(--border-subtle); color: var(--text-primary);"
					>
						{role}
					</span>
				{/each}
			</div>

			<div class="flex flex-wrap items-center gap-x-5 gap-y-2 text-[12px]" style="color: var(--text-secondary);">
				<span class="inline-flex items-center gap-1.5">
					<MapPin size={13} strokeWidth={1.5} style="color: var(--text-muted);" aria-hidden="true" />
					<strong style="color: var(--text-primary);">{i18n.dict.opportunities.criteriaLocationMode}:</strong>
					{formatRegionSummary()}
				</span>
				<div class="inline-flex flex-wrap items-center gap-1.5">
					{#each activeModalities as mode (mode)}
						<span
							class="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold"
							style="background-color: var(--accent-soft); border-color: var(--status-running-border); color: var(--accent-link);"
						>
							{workModeLabel(mode)}
						</span>
					{/each}
				</div>
				<span class="inline-flex items-center gap-1.5 tabular-nums">
					<strong style="color: var(--text-primary);">{i18n.dict.opportunities.criteriaMinFit}:</strong>
					&ge; {activeMinFit}%
				</span>
			</div>
		</div>

		<!-- Inline Collapsible Criteria Editor -->
		{#if criteriaEditorOpen}
			<form
				id="criteria-editor-panel"
				onsubmit={(e) => {
					e.preventDefault();
					void startSearch(true);
				}}
				class="border-t pt-3 mt-1 grid grid-cols-1 md:grid-cols-12 gap-3"
				style="border-color: var(--border-subtle);"
			>
				<div class="md:col-span-6 flex flex-col gap-1">
					<label for="opp-criteria-roles" class="text-[12px] font-medium">
						{i18n.dict.opportunities.criteriaRolesHint}
					</label>
					<textarea
						id="opp-criteria-roles"
						rows="3"
						class="input-field font-mono-tech text-[12px]"
						bind:value={editRolesText}
						oninput={() => (criteriaDirty = true)}
					></textarea>
				</div>

				<div class="md:col-span-3 flex flex-col gap-1">
					<label for="opp-criteria-city" class="text-[12px] font-medium">
						{i18n.dict.opportunities.criteriaHybridCity}
					</label>
					<input
						id="opp-criteria-city"
						type="text"
						class="input-field"
						bind:value={editHybridCity}
						oninput={() => (criteriaDirty = true)}
					/>
				</div>

				<div class="md:col-span-3 flex flex-col gap-1">
					<label for="opp-criteria-minfit" class="text-[12px] font-medium tabular-nums">
						{i18n.dict.opportunities.criteriaMinFit}: <strong>{editMinFit}%</strong>
					</label>
					<input
						id="opp-criteria-minfit"
						type="range"
						min="50"
						max="95"
						step="5"
						bind:value={editMinFit}
						oninput={() => (criteriaDirty = true)}
					/>
				</div>

				<fieldset class="md:col-span-12 border-0 p-0 m-0 flex flex-col gap-1.5">
					<legend class="text-[12px] font-medium p-0">
						{i18n.dict.opportunities.criteriaWorkModes}
					</legend>
					<div class="flex flex-wrap items-center gap-2">
						{#each WORK_MODE_OPTIONS as mode (mode)}
							{@const checked = editModalities.includes(mode)}
							<label
								class="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12px] font-medium cursor-pointer select-none transition-colors"
								style={checked
									? 'background-color: var(--accent-soft); border-color: var(--accent-primary); color: var(--accent-link);'
									: 'background-color: var(--bg-elevated); border-color: var(--border-subtle); color: var(--text-secondary);'}
							>
								<input
									type="checkbox"
									checked={checked}
									onchange={() => toggleEditModality(mode)}
								/>
								<span>{workModeLabel(mode)}</span>
							</label>
						{/each}
					</div>
				</fieldset>

				<div class="md:col-span-12 flex flex-wrap items-center justify-end gap-2">
					<button
						type="button"
						class="btn-secondary text-[12px]"
						onclick={() => {
							editRolesText = activeRoles.join('\n');
							editModalities = [...activeModalities];
							editHybridCity = activeHybridCity;
							editMinFit = activeMinFit;
							criteriaDirty = false;
							criteriaEditorOpen = false;
						}}
					>
						{i18n.dict.app.cancel}
					</button>
					<button type="submit" class="btn-primary text-[12px]" disabled={savingCriteria || startingSearch}>
						<Sparkles size={13} strokeWidth={1.75} aria-hidden="true" />
						{i18n.dict.opportunities.saveAndSearch}
					</button>
				</div>
			</form>
		{/if}

		<!-- Live Progress Banner -->
		{#if isDiscoveryRunning}
			<div
				role="status"
				aria-live="polite"
				class="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3.5 py-2.5 text-[12px]"
				style="background-color: var(--status-running-bg); border-color: var(--status-running-border); color: var(--status-running-text);"
			>
				<div class="flex items-center gap-2 font-medium">
					<Loader2 size={14} strokeWidth={2} class="animate-spin shrink-0" aria-hidden="true" />
					<span>{i18n.dict.opportunities.searchingProgress}</span>
					{#if liveSearchRuns.length > 0}
						<span class="font-mono-tech text-[11px] tabular-nums">
							({liveSearchRuns.length})
						</span>
					{/if}
				</div>
				<a
					href="/agents"
					class="text-[12px] font-semibold underline"
					style="color: var(--status-running-text);"
				>
					{i18n.dict.opportunities.openAgentsCenter}
				</a>
			</div>
		{/if}
	</section>

	<!-- Compact Single-Row Filter Toolbar -->
	<div class="surface-card p-3 flex flex-wrap items-center gap-2">
		<div class="relative min-w-[200px] flex-1">
			<Search
				size={14}
				strokeWidth={1.5}
				class="pointer-events-none absolute top-2.5 left-2.5"
				style="color: var(--text-muted);"
				aria-hidden="true"
			/>
			<input
				type="search"
				class="input-field"
				style="padding-left: 2.15rem;"
				aria-label={i18n.dict.opportunities.searchPlaceholder}
				bind:value={searchQuery}
				placeholder={i18n.dict.opportunities.searchPlaceholder}
			/>
		</div>

		<select
			class="input-field filter-select"
			aria-label={i18n.dict.opportunities.colVerification}
			bind:value={statusFilter}
		>
			<option value="ALL">{i18n.dict.opportunities.allStatuses}</option>
			<option value="ACTIVE">{i18n.dict.status.ACTIVE}</option>
			<option value="CLOSED">{i18n.dict.status.CLOSED}</option>
			<option value="UNKNOWN">{i18n.dict.status.UNKNOWN}</option>
		</select>

		<select
			class="input-field filter-select"
			aria-label={i18n.dict.opportunities.colWorkMode}
			bind:value={workModeFilter}
		>
			<option value="ALL">{i18n.dict.opportunities.allWorkModes}</option>
			<option value="REMOTE">{i18n.dict.status.REMOTE}</option>
			<option value="HYBRID">{i18n.dict.status.HYBRID}</option>
			<option value="ONSITE">{i18n.dict.status.ONSITE}</option>
		</select>

		<select
			class="input-field filter-select"
			aria-label={i18n.dict.opportunities.minFitLabel}
			bind:value={minFitFilter}
		>
			<option value={0}>{i18n.dict.opportunities.minFitAll}</option>
			<option value={80}>Fit &gt;= 80%</option>
			<option value={70}>Fit &gt;= 70%</option>
		</select>

		<label class="inline-flex items-center gap-1.5 text-[12px] px-2 cursor-pointer whitespace-nowrap">
			<input type="checkbox" bind:checked={hasSalaryOnly} />
			<span>{i18n.dict.opportunities.hasSalaryOnly}</span>
		</label>

		<button
			type="button"
			class="btn-secondary text-[12px] whitespace-nowrap"
			onclick={() => {
				searchQuery = '';
				statusFilter = 'ALL';
				workModeFilter = 'ALL';
				minFitFilter = 0;
				hasSalaryOnly = false;
			}}
		>
			{i18n.dict.app.clearFilters}
		</button>

		<span class="ml-auto text-[12px] tabular-nums whitespace-nowrap" style="color: var(--text-muted);">
			{interpolate(i18n.dict.opportunities.showingCount, {
				shown: filteredJobs.length,
				total: jobs.length
			})}
		</span>
	</div>

	{#if error === 'HTTP_401' && !auth.isAuthenticated}
		<div
			role="alert"
			class="surface-card p-4 flex flex-wrap items-center justify-between gap-3 border"
			style="border-color: var(--accent-primary);"
		>
			<div class="flex flex-col gap-0.5">
				<strong class="text-[14px]" style="color: var(--text-primary);">
					{i18n.locale === 'pt-BR'
						? 'Sessão não iniciada — entre com sua conta Google'
						: 'Session not signed in — sign in with Google'}
				</strong>
				<span class="text-[12px]" style="color: var(--text-secondary);">
					{i18n.locale === 'pt-BR'
						? 'Faça login para carregar seus critérios salvos, buscar vagas com Vertex AI e adaptar seu currículo.'
						: 'Sign in to load your saved criteria, discover jobs with Vertex AI, and tailor your resume.'}
				</span>
			</div>
			<button type="button" class="btn-primary text-[13px]" onclick={handleSignInFromBanner}>
				{i18n.locale === 'pt-BR' ? 'Entrar com Google' : 'Sign in with Google'}
			</button>
		</div>
	{:else if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={() => loadOpportunities(false)}
		/>
	{/if}

	{#if loading}
		<div class="surface-card p-5">
			<LoadingSkeleton rows={6} height="40px" />
		</div>
	{:else if filteredJobs.length === 0}
		<EmptyState
			title={i18n.dict.opportunities.emptyTitle}
			description={i18n.dict.opportunities.emptyDesc}
		>
			{#snippet icon()}
				<Briefcase size={20} strokeWidth={1.5} />
			{/snippet}
			{#snippet action()}
				<div class="flex flex-wrap items-center justify-center gap-2">
					<button
						type="button"
						class="btn-primary"
						disabled={startingSearch || savingCriteria}
						onclick={() => startSearch(false)}
					>
						<Sparkles size={15} strokeWidth={1.75} aria-hidden="true" />
						{i18n.dict.opportunities.startSearch}
					</button>
					<button type="button" class="btn-secondary" onclick={() => (importOpen = true)}>
						<Plus size={15} strokeWidth={1.5} aria-hidden="true" />
						{i18n.dict.opportunities.importManual}
					</button>
				</div>
			{/snippet}
		</EmptyState>
	{:else}
		<!-- Master-Detail Layout when a job is selected -->
		<div class={selectedJobId ? 'grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_420px] gap-4 items-start' : ''}>
			<!-- svelte-ignore a11y_no_noninteractive_tabindex (Scrollable region requires keyboard access.) -->
			<div
				class="surface-card overflow-x-auto"
				tabindex="0"
				role="region"
				aria-label={i18n.dict.opportunities.title}
			>
				<table class="w-full min-w-[980px] border-collapse text-left text-[13px]">
					<thead>
						<tr
							class="border-b text-[11px] font-semibold uppercase tracking-wider"
							style="background-color: var(--bg-elevated); border-color: var(--border-subtle); color: var(--text-muted);"
						>
							<th class="px-4 py-2.5">{i18n.dict.opportunities.colRoleCompany}</th>
							<th class="px-3 py-2.5">{i18n.dict.opportunities.colLocation}</th>
							<th class="px-3 py-2.5">{i18n.dict.opportunities.colWorkModeOnly}</th>
							<th class="px-3 py-2.5">{i18n.dict.opportunities.colSource}</th>
							<th class="px-3 py-2.5">{i18n.dict.opportunities.colVerification}</th>
							<th class="px-3 py-2.5">{i18n.dict.opportunities.colSalary}</th>
							<th class="px-3 py-2.5 text-right">{i18n.dict.opportunities.colFitConfidence}</th>
							<th class="px-3 py-2.5 text-right">{i18n.dict.opportunities.colGaps}</th>
							<th class="px-4 py-2.5 text-right">{i18n.dict.opportunities.colActions}</th>
						</tr>
					</thead>
					<tbody>
						{#each filteredJobs as job (job.id)}
							{@const isSelected = selectedJobId === job.id}
							{@const externalJobUrl = toSafeHttpUrl(job.canonicalUrl)}
							{@const isBrazilJob = isExplicitBrazilLocation(job.location)}
							<!-- svelte-ignore a11y_click_events_have_key_events a11y_no_noninteractive_element_interactions (Keyboard users activate the row via the title button inside.) -->
							<tr
								class="border-b last:border-b-0 cursor-pointer transition-colors {job.verificationStatus === 'CLOSED' ? 'opacity-65' : ''}"
								style={isSelected
									? 'border-color: var(--border-subtle); background-color: var(--accent-soft);'
									: 'border-color: var(--border-subtle);'}
								onclick={(e) => {
									const target = e.target as HTMLElement | null;
									if (target?.closest('a, button, input, select')) return;
									selectJob(job);
								}}
							>
								<td class="px-4 py-3">
									<div class="flex items-start gap-1.5">
										<button
											type="button"
											aria-pressed={isSelected}
											class="text-left font-semibold bg-transparent border-0 p-0 cursor-pointer hover:underline"
											style="color: {isSelected ? 'var(--accent-link)' : 'var(--text-primary)'};"
											onclick={() => selectJob(job)}
										>
											{job.title}
										</button>
										{#if externalJobUrl}
											<a
												href={externalJobUrl}
												target="_blank"
												rel="noopener noreferrer"
												class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded transition-colors hover:opacity-80"
												style="color: var(--accent-link);"
												aria-label={i18n.locale === 'pt-BR'
													? `Abrir vaga original: ${job.title}`
													: `Open original posting: ${job.title}`}
												title={i18n.locale === 'pt-BR' ? 'Abrir vaga na origem' : 'Open original posting'}
												onclick={(e) => e.stopPropagation()}
											>
												<ExternalLink size={14} strokeWidth={1.75} aria-hidden="true" />
											</a>
										{/if}
									</div>
									<span class="text-[12px]" style="color: var(--text-muted);">{job.company}</span>
								</td>
								<td class="px-3 py-3 text-[12px]">
									<div class="flex items-start gap-1.5">
										<MapPin
											size={13}
											strokeWidth={1.75}
											class="shrink-0 mt-0.5"
											style="color: {isBrazilJob ? 'var(--status-active-text)' : 'var(--text-muted)'};"
											aria-hidden="true"
										/>
										<div class="flex flex-col gap-1 min-w-0">
											<span class="font-medium leading-snug" style="color: var(--text-primary);">
												{formatJobLocation(job.location, job.workMode)}
											</span>
											{#if isBrazilJob}
												<span
													class="inline-flex items-center self-start rounded-full border px-2 py-0.25 text-[10px] font-semibold leading-tight"
													style="background-color: var(--status-active-bg); border-color: var(--status-active-border); color: var(--status-active-text);"
												>
													{i18n.dict.opportunities.locationBrazilBadge}
												</span>
											{/if}
										</div>
									</div>
								</td>
								<td class="px-3 py-3 text-[12px]">
									<span class="font-medium">{i18n.status(job.workMode)}</span>
								</td>
								<td class="px-3 py-3">
									<StatusBadge tone="unknown" label={job.atsSource} mono />
									{#if job.mergedSourcesCount > 1}
										<span class="block text-[11px] mt-0.5" style="color: var(--text-muted);">
											{interpolate(i18n.dict.opportunities.mergedSources, {
												count: job.mergedSourcesCount
											})}
										</span>
									{/if}
								</td>
								<td class="px-3 py-3">
									<StatusBadge
										tone={job.verificationStatus === 'ACTIVE'
											? 'active'
											: job.verificationStatus === 'CLOSED'
												? 'closed'
												: 'unknown'}
										label={i18n.status(job.verificationStatus)}
									/>
									<span class="block text-[11px] mt-0.5 tabular-nums" style="color: var(--text-muted);">
										{formatDateTime(job.verifiedAt, i18n.locale)}
									</span>
								</td>
								<td class="px-3 py-3 text-[12px] tabular-nums">
									{formatSalary(job.salary, i18n.locale)}
								</td>
								<td class="px-3 py-3 text-right tabular-nums">
									<span class="font-semibold block">
										{i18n.dict.opportunities.fitLabel}: {job.fitScore !== null ? `${job.fitScore}%` : '—'}
									</span>
									<span class="text-[11px]" style="color: var(--text-muted);">
										{i18n.dict.opportunities.confidenceLabel}:
										{job.confidenceScore !== null ? `${job.confidenceScore}%` : '—'}
									</span>
								</td>
								<td class="px-3 py-3 text-right font-mono-tech tabular-nums">
									{job.gapsCount}
								</td>
								<td class="px-4 py-3 text-right">
									<div class="inline-flex items-center gap-1.5">
										<button
											type="button"
											class="btn-secondary text-[12px] py-1 px-2"
											onclick={() => selectJob(job)}
										>
											{i18n.dict.opportunities.inspectJob}
										</button>
										<button
											type="button"
											class="btn-primary text-[12px] py-1 px-2"
											onclick={() =>
												triggerCv(job.id, job.language ?? (i18n.locale === 'pt-BR' ? 'PT' : 'EN'))}
										>
											<Sparkles size={13} strokeWidth={1.5} aria-hidden="true" />
											{i18n.dict.opportunities.generateTailoredCv}
										</button>
									</div>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>

			<!-- Right-Hand Intelligence & CV Adaptation Inspector -->
			{#if selectedJobId && selectedSummaryJob}
				<aside
					aria-label={i18n.dict.opportunities.inspectorTitle}
					class="surface-card p-4 flex flex-col gap-4 xl:sticky xl:top-4"
				>
					<!-- Inspector Header -->
					<div class="flex items-start justify-between gap-2 pb-3 border-b" style="border-color: var(--border-subtle);">
						<div class="min-w-0">
							<h3 class="text-[16px] font-semibold leading-snug m-0">
								{selectedDetail?.title ?? selectedSummaryJob.title}
							</h3>
							<p class="text-[12px] mt-0.5 m-0" style="color: var(--text-secondary);">
								{selectedDetail?.company ?? selectedSummaryJob.company}
							</p>
							<div class="flex flex-wrap items-center gap-1.5 mt-2">
								<StatusBadge
									tone={selectedSummaryJob.verificationStatus === 'ACTIVE'
										? 'active'
										: selectedSummaryJob.verificationStatus === 'CLOSED'
											? 'closed'
											: 'unknown'}
									label={i18n.status(selectedSummaryJob.verificationStatus)}
								/>
								<StatusBadge tone="unknown" label={selectedSummaryJob.atsSource} mono />
								<span class="text-[11px]" style="color: var(--text-muted);">
									{i18n.status(selectedSummaryJob.workMode)}
									{#if selectedSummaryJob.location}
										· {selectedSummaryJob.location}
									{/if}
								</span>
							</div>
							<p class="text-[12px] mt-1.5 mb-0 tabular-nums" style="color: var(--text-secondary);">
								<strong>{i18n.dict.opportunities.colSalary}:</strong>
								{formatSalary(selectedDetail?.salary ?? selectedSummaryJob.salary, i18n.locale)}
							</p>
						</div>

						<button
							type="button"
							class="btn-secondary p-1.5 shrink-0"
							aria-label={i18n.dict.app.close}
							onclick={closeInspector}
						>
							<X size={15} strokeWidth={1.75} aria-hidden="true" />
						</button>
					</div>

					{#if inspectorSafeUrl}
						<a
							href={inspectorSafeUrl}
							target="_blank"
							rel="noopener noreferrer"
							class="btn-secondary text-[12px] py-1.5 no-underline self-start"
						>
							<ExternalLink size={13} strokeWidth={1.5} aria-hidden="true" />
							{i18n.dict.jobDetail.openExternalAts}
						</a>
					{/if}

					{#if selectedDetail?.promptInjectionFlagged}
						<div
							role="status"
							class="flex items-start gap-2 rounded-lg border px-3 py-2 text-[12px]"
							style="background-color: var(--status-warning-bg); border-color: var(--status-warning-border); color: var(--status-warning-text);"
						>
							<ShieldAlert size={15} strokeWidth={1.5} class="shrink-0 mt-0.5" aria-hidden="true" />
							<span>{i18n.dict.jobDetail.promptInjectionWarning}</span>
						</div>
					{/if}

					<!-- Explainable Fit Score + Separate Confidence -->
					<div class="grid grid-cols-2 gap-2.5">
						<div class="surface-elevated p-3 flex flex-col gap-1.5">
							<span class="text-[11px] uppercase font-semibold" style="color: var(--text-muted);">
								{i18n.dict.opportunities.fitLabel}
							</span>
							<p class="tabular-nums text-[20px] font-bold m-0">
								{inspectorFitScore !== null ? `${inspectorFitScore}%` : '—'}
							</p>
							<div
								class="h-1.5 w-full rounded-full overflow-hidden"
								style="background-color: var(--bg-subtle);"
								role="progressbar"
								aria-label={i18n.dict.opportunities.fitLabel}
								aria-valuenow={inspectorFitScore ?? 0}
								aria-valuemin={0}
								aria-valuemax={100}
							>
								<div
									class="h-full rounded-full transition-all"
									style="width: {Math.max(0, Math.min(100, inspectorFitScore ?? 0))}%; background-color: var(--accent-primary);"
								></div>
							</div>
						</div>

						<div class="surface-elevated p-3 flex flex-col gap-1.5">
							<span class="text-[11px] uppercase font-semibold" style="color: var(--text-muted);">
								{i18n.dict.opportunities.confidenceLabel}
							</span>
							<p class="tabular-nums text-[20px] font-bold m-0">
								{inspectorConfScore !== null ? `${inspectorConfScore}%` : '—'}
							</p>
							<span class="text-[11px]" style="color: var(--text-muted);">
								{i18n.dict.jobDetail.evidenceScore}
							</span>
						</div>
					</div>

					{#if detailLoading}
						<LoadingSkeleton rows={4} height="28px" />
					{:else if detailError}
						<p role="alert" class="text-[12px] m-0" style="color: var(--status-closed-text);">
							{detailError}
						</p>
					{:else}
						<!-- Vertex AI Analytical Summary -->
						<div class="flex flex-col gap-1.5">
							<h4 class="text-[13px] font-semibold m-0">{i18n.dict.jobDetail.aiSummary}</h4>
							{#if selectedDetail?.aiSummary}
								<p class="text-[12px] leading-relaxed m-0" style="color: var(--text-secondary);">
									{selectedDetail.aiSummary}
								</p>
							{:else}
								<p class="text-[12px] m-0 italic" style="color: var(--text-muted);">
									{i18n.dict.opportunities.aiSummaryProcessing}
								</p>
							{/if}
						</div>

						<!-- Matched Requirements & Evidence -->
						<div class="flex flex-col gap-2">
							<h4 class="text-[13px] font-semibold m-0 flex items-center gap-1.5">
								<CheckCircle2 size={14} strokeWidth={1.75} style="color: var(--status-active-text);" aria-hidden="true" />
								{i18n.dict.opportunities.matchedRequirements}
							</h4>
							{#if inspectorMatchedReqs.length > 0}
								<ul class="list-none p-0 m-0 flex flex-col gap-1.5">
									{#each inspectorMatchedReqs as req (req.id)}
										<li
											class="rounded-md border px-2.5 py-2 text-[12px] flex flex-col gap-1"
											style="border-color: var(--border-subtle); background-color: var(--bg-elevated);"
										>
											<span style="color: var(--text-primary);">{req.text}</span>
											{#if req.matchedEvidenceIds.length > 0}
												<div class="flex flex-wrap gap-1">
													{#each req.matchedEvidenceIds as evId (evId)}
														<StatusBadge tone="evidence" label={`[${evId}]`} mono />
													{/each}
												</div>
											{/if}
										</li>
									{/each}
								</ul>
							{:else if selectedDetail && selectedDetail.matchedEvidence.length > 0}
								<div class="flex flex-wrap gap-1.5">
									{#each selectedDetail.matchedEvidence as ev (ev.id)}
										<StatusBadge tone="evidence" label={`[${ev.id}]`} mono />
									{/each}
								</div>
							{:else}
								<p class="text-[12px] m-0" style="color: var(--text-muted);">
									{i18n.dict.opportunities.noRequirementsYet}
								</p>
							{/if}
						</div>

						<!-- Honest Gaps -->
						<div class="flex flex-col gap-2">
							<h4 class="text-[13px] font-semibold m-0 flex items-center gap-1.5">
								<AlertTriangle size={14} strokeWidth={1.75} style="color: var(--status-warning-text);" aria-hidden="true" />
								{i18n.dict.opportunities.gapsTitle}
							</h4>
							{#if inspectorCombinedGaps.length > 0}
								<ul class="list-none p-0 m-0 flex flex-col gap-1.5">
									{#each inspectorCombinedGaps as gap (gap)}
										<li
											class="rounded-md border px-2.5 py-2 text-[12px] flex items-start gap-1.5"
											style="background-color: var(--status-warning-bg); border-color: var(--status-warning-border); color: var(--status-warning-text);"
										>
											<AlertTriangle size={13} strokeWidth={1.75} class="shrink-0 mt-0.5" aria-hidden="true" />
											<span>{gap}</span>
										</li>
									{/each}
								</ul>
							{:else}
								<p class="text-[12px] m-0" style="color: var(--text-muted);">
									{i18n.dict.opportunities.noGapsDetected}
								</p>
							{/if}
						</div>

						<!-- How to Tailor CV Action Card -->
						<div
							class="rounded-lg border p-3.5 flex flex-col gap-2.5"
							style="background-color: var(--bg-elevated); border-color: var(--border-subtle);"
						>
							<h4 class="text-[13px] font-semibold m-0 flex items-center gap-1.5">
								<FileText size={14} strokeWidth={1.75} style="color: var(--accent-link);" aria-hidden="true" />
								{i18n.dict.opportunities.howToTailorTitle}
							</h4>
							<ul class="list-disc pl-4 m-0 text-[12px] flex flex-col gap-1" style="color: var(--text-secondary);">
								{#if (selectedDetail?.matchedEvidence.length ?? 0) > 0}
									<li>
										{interpolate(i18n.dict.opportunities.tailorEmphasisHint, {
											count: selectedDetail?.matchedEvidence.length ?? 0
										})}
									</li>
								{/if}
								{#if inspectorCombinedGaps.length > 0}
									<li>
										{interpolate(i18n.dict.opportunities.tailorGapsHint, {
											count: inspectorCombinedGaps.length
										})}
									</li>
								{/if}
								<li>{i18n.dict.opportunities.tailorReadyHint}</li>
							</ul>

							<div class="flex flex-col gap-2 pt-1">
								<button
									type="button"
									class="btn-primary w-full text-[12px]"
									disabled={adaptingLang !== null}
									onclick={() => triggerCv(selectedSummaryJob.id, 'PT')}
								>
									<Sparkles size={14} strokeWidth={1.75} aria-hidden="true" />
									{i18n.dict.opportunities.adaptCvPt}
								</button>
								<button
									type="button"
									class="btn-secondary w-full text-[12px]"
									disabled={adaptingLang !== null}
									onclick={() => triggerCv(selectedSummaryJob.id, 'EN')}
								>
									<Sparkles size={14} strokeWidth={1.75} aria-hidden="true" />
									{i18n.dict.opportunities.adaptCvEn}
								</button>
							</div>

							<div class="flex flex-wrap items-center justify-between gap-2 pt-1 text-[12px]">
								<a
									href="/cv-studio?jobId={selectedSummaryJob.id}"
									class="font-semibold no-underline hover:underline"
									style="color: var(--accent-link);"
								>
									{i18n.dict.opportunities.openCvStudio} &rarr;
								</a>
								<a
									href="/opportunities/{selectedSummaryJob.id}"
									class="font-medium no-underline hover:underline"
									style="color: var(--text-secondary);"
								>
									{i18n.dict.opportunities.openFullDetails} &rarr;
								</a>
							</div>
						</div>
					{/if}
				</aside>
			{/if}
		</div>
	{/if}
</section>

<Modal
	open={importOpen}
	title={i18n.dict.opportunities.modalImportTitle}
	description={i18n.dict.opportunities.modalImportDesc}
	onClose={() => (importOpen = false)}
>
	<form id="manual-import-form" onsubmit={handleManualImport} class="flex flex-col gap-3">
		<label class="flex flex-col gap-1">
			<span class="text-[12px] font-medium">{i18n.dict.opportunities.fieldUrl}</span>
			<input type="url" required class="input-field" bind:value={manualUrl} placeholder="https://..." />
		</label>
		<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
			<label class="flex flex-col gap-1">
				<span class="text-[12px] font-medium">{i18n.dict.opportunities.fieldTitle}</span>
				<input type="text" class="input-field" bind:value={manualTitle} />
			</label>
			<label class="flex flex-col gap-1">
				<span class="text-[12px] font-medium">{i18n.dict.opportunities.fieldCompany}</span>
				<input type="text" class="input-field" bind:value={manualCompany} />
			</label>
		</div>
		<label class="flex flex-col gap-1">
			<span class="text-[12px] font-medium">{i18n.dict.opportunities.fieldDescription}</span>
			<textarea rows="6" required class="input-field" bind:value={manualJd}></textarea>
		</label>
	</form>
	{#snippet footer()}
		<button type="button" class="btn-secondary" onclick={() => (importOpen = false)}>
			{i18n.dict.app.cancel}
		</button>
		<button type="submit" form="manual-import-form" class="btn-primary" disabled={importing}>
			{i18n.dict.opportunities.importSubmit}
		</button>
	{/snippet}
</Modal>

<style>
	.filter-select {
		width: auto;
		min-width: 140px;
		max-width: 190px;
	}
</style>
