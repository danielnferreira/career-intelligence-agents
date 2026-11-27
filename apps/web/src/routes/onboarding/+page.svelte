<script lang="ts">
	import { CheckCircle2, FileUp, Lock, ShieldCheck } from 'lucide-svelte';
	import { DEFAULT_USER_SETTINGS } from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { toast } from '$stores/toast.svelte';
	import { computeSha256Hex, validatePdfBufferClient } from '$utils/formatters';
	import StatusBadge from '$components/StatusBadge.svelte';
	import { signInGoogle, signOutGoogle } from '$lib/auth/firebase';
	import { auth } from '$stores/auth.svelte';
	import { loadAccount, saveProfile, savePreferences } from '$graphql/account';
	import { uploadBaseCv } from '$graphql/http';
	let displayName = $state('');
	let saving = $state(false);
	let selectedPt: File | null = null;
	let selectedEn: File | null = null;
	let loadedAccount = false;

	async function hydrateSavedAccount() {
		if (!auth.isAuthenticated || loadedAccount) return;
		loadedAccount = true;
		try {
			const account = await loadAccount();
			if (account.profile?.profileData?.displayName && !displayName) {
				displayName = account.profile.profileData.displayName;
			}
			if (account.profile?.profileData?.consentVersion) {
				consentProcessing = true;
				consentManualOnly = true;
			}
			const prefs = account.preferences?.preferencesData;
			if (prefs?.roles?.length) targetRolesInput = prefs.roles.join(', ');
			if (prefs?.hybridCity) hybridCity = prefs.hybridCity;
			if (typeof prefs?.minimumMatch === 'number') minFitScore = prefs.minimumMatch;
			for (const doc of account.baseCvs ?? []) {
				if (doc.language === 'PT' && !ptFile) ptFile = { name: doc.filename, sha256: doc.sha256 };
				if (doc.language === 'EN' && !enFile) enFile = { name: doc.filename, sha256: doc.sha256 };
			}
		} catch {
			loadedAccount = false;
		}
	}

	$effect(() => {
		if (auth.isAuthenticated) void hydrateSavedAccount();
		else loadedAccount = false;
	});

	async function login() {
		try {
			const user = await signInGoogle();
			if (!displayName) displayName = user.displayName ?? '';
			await hydrateSavedAccount();
		} catch (cause) {
			toast.push(cause instanceof Error ? cause.message : 'AUTH_FAILED', 'error');
		}
	}

	let consentProcessing = $state(false);
	let consentManualOnly = $state(false);
	let ptFile = $state<{ name: string; sha256: string } | null>(null);
	let enFile = $state<{ name: string; sha256: string } | null>(null);
	let targetRolesInput = $state(DEFAULT_USER_SETTINGS.targetRoles.join(', '));
	let hybridCity = $state(DEFAULT_USER_SETTINGS.hybridCity);
	let minFitScore = $state(DEFAULT_USER_SETTINGS.minFitScore);

	async function handleFilePick(lang: 'PT' | 'EN', event: Event) {
		const input = event.currentTarget as HTMLInputElement;
		const file = input.files?.[0];
		if (!file) return;
		const buffer = await file.arrayBuffer();
		const check = validatePdfBufferClient(file.name, new Uint8Array(buffer));
		if (!check.valid) {
			toast.push(`PDF rejected (${check.reason}). Max 15 MB valid PDF required.`, 'error');
			input.value = '';
			return;
		}
		const sha256 = await computeSha256Hex(buffer);
		if (lang === 'PT') selectedPt = file; else selectedEn = file;
		if (lang === 'PT') ptFile = { name: file.name, sha256 };
		else enFile = { name: file.name, sha256 };
	}

	async function handleComplete(event: SubmitEvent) {
		event.preventDefault();
		if (!consentProcessing || !consentManualOnly) {
			toast.push(i18n.dict.onboarding.stepConsent, 'error');
			return;
		}
		saving = true;
		try {
			const account = await loadAccount();
			await saveProfile({ displayName, consentVersion: 'lgpd-manual-v1', locale: i18n.locale === 'pt-BR' ? 'pt-BR' : 'en', summary: account.profile?.profileData?.summary ?? '' }, account.profile?.version ?? 0);
			if (selectedPt) await uploadBaseCv(selectedPt, 'PT');
			if (selectedEn) await uploadBaseCv(selectedEn, 'EN');
			await savePreferences({ roles: targetRolesInput.split(',').map(value => value.trim()).filter(Boolean), hybridCity, minimumMatch: minFitScore }, account.preferences?.version ?? 0);
			toast.push(i18n.dict.onboarding.completeSetup, 'success');
		} catch (cause) { toast.push(cause instanceof Error ? cause.message : 'SAVE_FAILED', 'error'); }
		finally { saving = false; }
	}
</script>

<svelte:head>
	<title>{i18n.dict.onboarding.title} — {i18n.dict.app.name}</title>
</svelte:head>

<section class="mx-auto max-w-4xl flex flex-col gap-5">
	<div>
		<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight m-0">
			{i18n.dict.onboarding.title}
		</h2>
		<p class="text-[13px] mt-0.5 m-0" style="color: var(--text-secondary);">
			{i18n.dict.onboarding.subtitle}
		</p>
	</div>

	<form onsubmit={handleComplete} class="flex flex-col gap-4">
		<!-- Step 1: Firebase Auth -->
		<div class="surface-card p-5 flex flex-col gap-3">
			<h3 class="text-[15px] font-semibold m-0 flex items-center gap-2">
				<Lock size={16} strokeWidth={1.5} style="color: var(--accent-primary);" />
				{i18n.dict.onboarding.stepAuth}
			</h3>
			<div>
				<button
					type="button"
					class="btn-primary"
					onclick={login}
				>
					Firebase Auth (Google Sign-In)
				</button>
				{#if auth.isAuthenticated}<button type="button" class="btn-secondary" onclick={() => signOutGoogle()}>{i18n.dict.onboarding.signOut}</button>{/if}
				<label class="flex flex-col gap-1 mt-3">{i18n.dict.onboarding.displayName}<input class="input-field" required bind:value={displayName} /></label>
			</div>
		</div>

		<!-- Step 2: LGPD & Manual-Only Consent -->
		<div class="surface-card p-5 flex flex-col gap-3">
			<h3 class="text-[15px] font-semibold m-0 flex items-center gap-2">
				<ShieldCheck size={16} strokeWidth={1.5} style="color: var(--accent-primary);" />
				{i18n.dict.onboarding.stepConsent}
			</h3>
			<label class="flex items-start gap-2.5 text-[13px] cursor-pointer">
				<input type="checkbox" bind:checked={consentProcessing} class="mt-0.5" />
				<span>{i18n.dict.onboarding.consentProcessing}</span>
			</label>
			<label class="flex items-start gap-2.5 text-[13px] cursor-pointer">
				<input type="checkbox" bind:checked={consentManualOnly} class="mt-0.5" />
				<span>{i18n.dict.onboarding.consentManualOnly}</span>
			</label>
		</div>

		<!-- Step 3: Base CVs (PT & EN) -->
		<div class="surface-card p-5 flex flex-col gap-3">
			<div class="flex flex-wrap items-center justify-between gap-2">
				<h3 class="text-[15px] font-semibold m-0 flex items-center gap-2">
					<FileUp size={16} strokeWidth={1.5} style="color: var(--accent-primary);" />
					{i18n.dict.onboarding.stepCvs}
				</h3>
				<StatusBadge tone="evidence" label="SHA-256 Immutable" mono />
			</div>
			<p class="text-[12px] m-0" style="color: var(--text-muted);">
				{i18n.dict.profile.baseCvsGuarantee}
			</p>
			<div class="grid grid-cols-1 md:grid-cols-2 gap-4">
				<label class="surface-elevated p-4 flex flex-col gap-2 cursor-pointer border-dashed">
					<span class="text-[12px] font-semibold">{i18n.dict.profile.uploadPt}</span>
					<input type="file" accept="application/pdf,.pdf" onchange={(e) => handleFilePick('PT', e)} class="text-[12px]" />
					{#if ptFile}
						<span class="text-[12px] flex items-center gap-1" style="color: var(--status-active-text);">
							<CheckCircle2 size={14} strokeWidth={1.5} />
							{ptFile.name}
						</span>
						<span class="font-mono-tech text-[11px] truncate" style="color: var(--text-muted);">
							sha256: {ptFile.sha256.slice(0, 24)}…
						</span>
					{/if}
				</label>

				<label class="surface-elevated p-4 flex flex-col gap-2 cursor-pointer border-dashed">
					<span class="text-[12px] font-semibold">{i18n.dict.profile.uploadEn}</span>
					<input type="file" accept="application/pdf,.pdf" onchange={(e) => handleFilePick('EN', e)} class="text-[12px]" />
					{#if enFile}
						<span class="text-[12px] flex items-center gap-1" style="color: var(--status-active-text);">
							<CheckCircle2 size={14} strokeWidth={1.5} />
							{enFile.name}
						</span>
						<span class="font-mono-tech text-[11px] truncate" style="color: var(--text-muted);">
							sha256: {enFile.sha256.slice(0, 24)}…
						</span>
					{/if}
				</label>
			</div>
		</div>

		<!-- Step 4: Initial Preferences -->
		<div class="surface-card p-5 flex flex-col gap-3">
			<h3 class="text-[15px] font-semibold m-0">{i18n.dict.onboarding.stepPrefs}</h3>
			<div class="grid grid-cols-1 md:grid-cols-2 gap-4">
				<label class="md:col-span-2 flex flex-col gap-1">
					<span class="text-[12px] font-medium">{i18n.dict.settings.targetRoles}</span>
					<input type="text" class="input-field" bind:value={targetRolesInput} />
				</label>
				<label class="flex flex-col gap-1">
					<span class="text-[12px] font-medium">
						{i18n.locale === 'pt-BR' ? 'Cidade base (Híbrido)' : 'Hybrid Base City'}
					</span>
					<input type="text" class="input-field" bind:value={hybridCity} />
				</label>
				<label class="flex flex-col gap-1">
					<span class="text-[12px] font-medium">{i18n.dict.settings.minFitScore}</span>
					<input type="number" min="50" max="100" class="input-field tabular-nums" bind:value={minFitScore} />
				</label>
			</div>
		</div>

		<div class="flex justify-end">
			<button
				type="submit"
				class="btn-primary"
				disabled={saving || !auth.isAuthenticated || !consentProcessing || !consentManualOnly}
			>
				{i18n.dict.onboarding.completeSetup}
			</button>
		</div>
	</form>
</section>
