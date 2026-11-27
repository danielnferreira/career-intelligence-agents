<script lang="ts">
	import { Save, Download, Trash2, ShieldAlert } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { DELETE_ACCOUNT_MUTATION } from '$graphql/queries';
	import { DEFAULT_USER_SETTINGS } from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { theme, type ThemePreference } from '$stores/theme.svelte';
	import { toast } from '$stores/toast.svelte';
	import StatusBadge from '$components/StatusBadge.svelte';
	import { onMount } from 'svelte';
	import { loadAccount, savePreferences } from '$graphql/account';
	import { apiFetch } from '$graphql/http';
	import type { DeleteAccountCascadeMutation, SearchPreferencesInput } from '$graphql/generated/graphql';
	let preferencesVersion = $state(0);
	let savedPreferences: SearchPreferencesInput = {};
	let error = $state<string | null>(null);
	let privacyOperation = $state('');
	let saving = $state(false);
	let exporting = $state(false);
	let exportId = $state('');
	let exportParts = $state<number[]>([]);
	onMount(async () => {
		try {
			const account = await loadAccount();
			preferencesVersion = account.preferences?.version ?? 0;
			const prefs = account.preferences?.preferencesData;
			if (prefs) {
				const { __typename: _, ...input } = prefs;
				savedPreferences = input;
				targetRolesText = prefs.roles.join('\n'); hybridCity = prefs.hybridCity;
				minFitScore = prefs.minimumMatch; autoDraftOptIn = prefs.autoDraftOptIn;
				retentionDays = prefs.retentionDays; timezone = prefs.timezone;
			}
		} catch (cause) { error = cause instanceof Error ? cause.message : 'LOAD_FAILED'; }
	});

	type SettingsTab = 'general' | 'search' | 'baseCvs' | 'privacy';
	let activeTab = $state<SettingsTab>('search');

	let targetRolesText = $state(DEFAULT_USER_SETTINGS.targetRoles.join('\n'));
	let hybridCity = $state(DEFAULT_USER_SETTINGS.hybridCity);
	let scheduleTime = $state(DEFAULT_USER_SETTINGS.scheduleTime);
	let timezone = $state(DEFAULT_USER_SETTINGS.timezone);
	let minFitScore = $state(DEFAULT_USER_SETTINGS.minFitScore);
	let autoDraftOptIn = $state(DEFAULT_USER_SETTINGS.autoDraftOptIn);
	let retentionDays = $state(DEFAULT_USER_SETTINGS.dataRetentionDays);
	let deleteConfirmText = $state('');

	const expectedDeleteToken = $derived(i18n.locale === 'pt-BR' ? 'EXCLUIR' : 'DELETE');

	async function saveSettings(event: SubmitEvent) {
		event.preventDefault();
		saving = true;
		try {
			const saved = await savePreferences({ ...savedPreferences, roles: targetRolesText.split('\n').map(v => v.trim()).filter(Boolean), hybridCity, minimumMatch: minFitScore, autoDraftOptIn, retentionDays, timezone }, preferencesVersion);
			preferencesVersion = saved.version;
			error = null;
			toast.push(i18n.dict.app.save, 'success');
		} catch (cause) { error = cause instanceof Error ? cause.message : 'SAVE_FAILED'; }
		finally { saving = false; }
	}

	async function exportData() {
		exporting = true;
		try {
			if (!exportId) {
				const response = await apiFetch('/v1/privacy/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ idempotency_key: crypto.randomUUID() }) });
				exportId = (await response.json()).id;
			}
			while (exporting) {
				const response = await apiFetch(`/v1/privacy/exports/${exportId}/advance`, { method: 'POST' });
				const operation = await response.json();
				if (operation.data.state === 'completed') {
					exportParts = operation.data.parts.map((_: unknown, index: number) => index);
					break;
				}
			}
		} catch (cause) { error = cause instanceof Error ? cause.message : 'EXPORT_FAILED'; }
		finally { exporting = false; }
	}
	async function downloadExport(part: number) {
		try {
			const response = await apiFetch(`/v1/privacy/exports/${exportId}/parts/${part}`);
			const url = URL.createObjectURL(await response.blob());
			const link = document.createElement('a'); link.href = url; link.download = `export-part-${part}.json`; link.click();
			setTimeout(() => URL.revokeObjectURL(url), 1000);
		} catch (cause) { error = cause instanceof Error ? cause.message : 'DOWNLOAD_FAILED'; }
	}

	async function handleDeleteAccount() {
		if (deleteConfirmText !== expectedDeleteToken) return;
		const res = await executeGraphQL<
			DeleteAccountCascadeMutation,
			{ confirmationToken: string }
		>(DELETE_ACCOUNT_MUTATION, { confirmationToken: deleteConfirmText });
		if (res.ok && res.data?.deleteAccountCascade.accepted) {
			privacyOperation = res.data.deleteAccountCascade.operationId;
			toast.push(i18n.dict.settings.deletionQueued, 'info');
			deleteConfirmText = '';
		} else {
			toast.push(
				res.disconnected ? i18n.dict.app.apiDisconnectedTitle : (res.error ?? 'Error'),
				'error'
			);
		}
	}

	function handleThemeChange(event: Event) {
		const value = (event.currentTarget as HTMLSelectElement).value as ThemePreference;
		theme.setPreference(value);
	}
</script>

<svelte:head>
	<title>{i18n.dict.settings.title} — {i18n.dict.app.name}</title>
</svelte:head>

<div class="flex flex-col gap-5">
	{#if error}<p role="alert">{error}</p>{/if}
	{#if privacyOperation}<p role="status">{i18n.dict.settings.deletionQueued}: {privacyOperation}</p>{/if}
	<div>
		<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight">
			{i18n.dict.settings.title}
		</h2>
		<p class="text-[13px] mt-0.5" style="color: var(--text-secondary);">
			{i18n.dict.settings.subtitle}
		</p>
	</div>

	<div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
		<!-- Vertical Tabs -->
		<nav aria-label="Settings sections" class="lg:col-span-3 surface-card p-2 flex flex-col gap-1">
			{#each [
				{ id: 'general', label: i18n.dict.settings.tabGeneral },
				{ id: 'search', label: i18n.dict.settings.tabSearch },
				{ id: 'baseCvs', label: i18n.dict.settings.tabBaseCvs },
				{ id: 'privacy', label: i18n.dict.settings.tabPrivacy }
			] as tab (tab.id)}
				<button
					type="button"
					onclick={() => (activeTab = tab.id as SettingsTab)}
					class="w-full text-left rounded-md px-3 py-2 text-[13px] font-medium border-0 cursor-pointer"
					style={activeTab === tab.id
						? 'background-color: var(--accent-soft); color: var(--accent-link);'
						: 'background-color: transparent; color: var(--text-secondary);'}
				>
					{tab.label}
				</button>
			{/each}
		</nav>

		<!-- Settings Content Panel -->
		<section class="lg:col-span-9 surface-card p-5">
			{#if activeTab === 'general'}
				<div class="flex flex-col gap-4 max-w-lg">
					<h3 class="text-[16px] font-semibold m-0">{i18n.dict.settings.tabGeneral}</h3>
					<div class="flex flex-col gap-1.5">
						<label for="set-locale" class="text-[12px] font-medium">Language / Idioma</label>
						<select
							id="set-locale"
							class="input-field"
							value={i18n.locale}
							onchange={(e) =>
								i18n.setLocale((e.currentTarget as HTMLSelectElement).value as 'pt-BR' | 'en-US')}
						>
							<option value="pt-BR">Português (Brasil)</option>
							<option value="en-US">English (US)</option>
						</select>
					</div>
					<div class="flex flex-col gap-1.5">
						<label for="set-theme" class="text-[12px] font-medium">Theme / Tema</label>
						<select
							id="set-theme"
							class="input-field"
							value={theme.preference}
							onchange={handleThemeChange}
						>
							<option value="system">System</option>
							<option value="light">{i18n.dict.topbar.themeLight}</option>
							<option value="dark">{i18n.dict.topbar.themeDark}</option>
						</select>
					</div>
					<div class="flex flex-col gap-1.5">
						<label for="set-tz" class="text-[12px] font-medium">Timezone</label>
						<input id="set-tz" type="text" class="input-field font-mono-tech" bind:value={timezone} />
					</div>
				</div>
			{:else if activeTab === 'search'}
				<form onsubmit={saveSettings} class="flex flex-col gap-4 max-w-2xl">
					<div class="flex flex-wrap items-center justify-between gap-2">
						<h3 class="text-[16px] font-semibold m-0">{i18n.dict.settings.tabSearch}</h3>
						<StatusBadge tone="warning" label={i18n.dict.settings.linkedinExcludedNote} />
					</div>

					<div class="flex flex-col gap-1.5">
						<label for="set-roles" class="text-[12px] font-medium">
							{i18n.dict.settings.targetRoles}
						</label>
						<textarea id="set-roles" rows="5" class="input-field font-mono-tech" bind:value={targetRolesText}></textarea>
					</div>

					<div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
						<div class="flex flex-col gap-1.5">
							<label for="set-region" class="text-[12px] font-medium">
								{i18n.dict.settings.regionDefaults}
							</label>
							<input
								id="set-region"
								type="text"
								class="input-field"
								value="BR · Remote (primary) / Hybrid ({hybridCity})"
								readonly
							/>
						</div>
						<div class="flex flex-col gap-1.5">
							<label for="set-hybrid" class="text-[12px] font-medium">Hybrid Base City</label>
							<input id="set-hybrid" type="text" class="input-field" bind:value={hybridCity} />
						</div>
					</div>

					<div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
						<div class="flex flex-col gap-1.5">
							<label for="set-sched" class="text-[12px] font-medium">
								{i18n.dict.settings.scheduleLabel}
							</label>
							<input
								id="set-sched"
								type="text"
								class="input-field font-mono-tech"
								value="Mon–Fri {scheduleTime} {timezone}"
								readonly
							/>
						</div>
						<div class="flex flex-col gap-1.5">
							<label for="set-fit" class="text-[12px] font-medium">
								{i18n.dict.settings.minFitScore}: <strong class="tabular-nums">{minFitScore}%</strong>
							</label>
							<input id="set-fit" type="range" min="50" max="95" step="5" bind:value={minFitScore} />
						</div>
					</div>

					<label class="flex items-start gap-2.5 text-[13px] cursor-pointer">
						<input type="checkbox" bind:checked={autoDraftOptIn} class="mt-0.5" />
						<span>{i18n.dict.settings.autoDraftOptIn}</span>
					</label>

					<div>
						<button type="submit" class="btn-primary" disabled={saving}>
							<Save size={14} strokeWidth={1.5} />
							{i18n.dict.app.save}
						</button>
					</div>
				</form>
			{:else if activeTab === 'baseCvs'}
				<div class="flex flex-col gap-3">
					<h3 class="text-[16px] font-semibold m-0">{i18n.dict.settings.tabBaseCvs}</h3>
					<p class="text-[13px] m-0" style="color: var(--text-secondary);">
						{i18n.dict.profile.baseCvsGuarantee}
					</p>
					<div>
						<a href="/profile" class="btn-secondary no-underline">
							{i18n.dict.nav.profile}
						</a>
					</div>
				</div>
			{:else}
				<div class="flex flex-col gap-5 max-w-xl">
					<h3 class="text-[16px] font-semibold m-0">{i18n.dict.settings.tabPrivacy}</h3>

					<div class="flex flex-col gap-1.5">
						<label for="set-ret" class="text-[12px] font-medium">
							{i18n.dict.settings.retentionLabel}
						</label>
						<input
							id="set-ret"
							type="number"
							min="30"
							max="730"
							class="input-field w-40 tabular-nums"
							bind:value={retentionDays}
						/>
					</div>

					<div>
						<button
							type="button"
							class="btn-secondary"
							onclick={exportData} disabled={exporting}
						>
							<Download size={14} strokeWidth={1.5} />
							{i18n.dict.settings.exportData}
						</button>
						{#if exporting}<button type="button" class="btn-secondary" onclick={() => exporting = false}>{i18n.dict.app.cancel}</button>{/if}
						{#each exportParts as part}<button type="button" class="btn-secondary" onclick={() => downloadExport(part)}>{i18n.dict.settings.exportData} {part + 1}</button>{/each}
					</div>

					<div
						class="rounded-lg border p-4 flex flex-col gap-3"
						style="border-color: var(--status-closed-border); background-color: var(--status-closed-bg);"
					>
						<p class="text-[13px] font-semibold m-0 flex items-center gap-1.5" style="color: var(--status-closed-text);">
							<ShieldAlert size={15} strokeWidth={1.5} />
							{i18n.dict.settings.deleteAccount}
						</p>
						<p class="text-[12px] m-0" style="color: var(--status-closed-text);">
							{i18n.dict.settings.deleteConfirmPrompt}
						</p>
						<input
							type="text"
							class="input-field"
							bind:value={deleteConfirmText}
							placeholder={expectedDeleteToken}
						/>
						<div>
							<button
								type="button"
								class="btn-danger"
								disabled={deleteConfirmText !== expectedDeleteToken}
								onclick={handleDeleteAccount}
							>
								<Trash2 size={14} strokeWidth={1.5} />
								{i18n.dict.settings.deleteAccount}
							</button>
						</div>
					</div>
				</div>
			{/if}
		</section>
	</div>
</div>
