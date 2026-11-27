<script lang="ts">
	import { Check, FileLock2, Upload, UserCheck } from 'lucide-svelte';
	import { onMount } from 'svelte';
	import { executeGraphQL } from '$graphql/client';
	import { PROFILE_QUERY } from '$graphql/queries';
	import { uploadBaseCv } from '$graphql/http';
	import type { ProfileScreenQuery } from '$graphql/generated/graphql';
	import type { BaseCvDocument, EvidenceCitation } from '$graphql/contracts-placeholder';
	import { i18n } from '$i18n/index.svelte';
	import { toast } from '$stores/toast.svelte';
	import StatusBadge from '$components/StatusBadge.svelte';
	import EmptyState from '$components/EmptyState.svelte';

	let baseCvs = $state<BaseCvDocument[]>([]);
	let evidenceItems = $state<EvidenceCitation[]>([]);
	let error = $state<string | null>(null);
	async function loadProfile() {
		const result = await executeGraphQL<ProfileScreenQuery>(PROFILE_QUERY);
		if (result.ok && result.data) {
			baseCvs = result.data.baseCvs;
			evidenceItems = result.data.evidenceCitations;
			error = null;
		} else error = result.error;
	}
	onMount(loadProfile);

	async function handleUpload(lang: 'PT' | 'EN', event: Event) {
		const input = event.currentTarget as HTMLInputElement;
		const file = input.files?.[0];
		if (!file) return;
		try { await uploadBaseCv(file, lang); await loadProfile(); }
		catch (cause) { toast.push(cause instanceof Error ? cause.message : 'UPLOAD_FAILED', 'error'); }
		finally { input.value = ''; }
	}

	async function approveEvidence(id: string) {
		try {
			const { apiFetch } = await import('$graphql/http');
			await apiFetch(`/v1/evidence/${encodeURIComponent(id)}/confirm`, { method: 'POST' });
			await loadProfile();
		} catch (cause) { toast.push(cause instanceof Error ? cause.message : 'CONFIRM_FAILED', 'error'); }
	}
</script>

<svelte:head>
	<title>{i18n.dict.profile.title} — {i18n.dict.app.name}</title>
</svelte:head>

<section class="flex flex-col gap-5">
	{#if error}<p role="alert">{error}</p>{/if}
	<div>
		<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight m-0">
			{i18n.dict.profile.title}
		</h2>
		<p class="text-[13px] mt-0.5 m-0" style="color: var(--text-secondary);">
			{i18n.dict.profile.subtitle}
		</p>
	</div>

	<section class="surface-card p-5 flex flex-col gap-3">
		<div class="flex flex-wrap items-center justify-between gap-2">
			<h3 class="text-[15px] font-semibold m-0 flex items-center gap-2">
				<FileLock2 size={16} strokeWidth={1.5} style="color: var(--accent-primary);" />
				{i18n.dict.profile.baseCvsTitle}
			</h3>
			<div class="flex items-center gap-2">
				<label class="btn-secondary text-[12px] cursor-pointer">
					<Upload size={14} strokeWidth={1.5} />
					{i18n.dict.profile.uploadPt}
					<input type="file" accept=".pdf,application/pdf" class="hidden" onchange={(e) => handleUpload('PT', e)} />
				</label>
				<label class="btn-secondary text-[12px] cursor-pointer">
					<Upload size={14} strokeWidth={1.5} />
					{i18n.dict.profile.uploadEn}
					<input type="file" accept=".pdf,application/pdf" class="hidden" onchange={(e) => handleUpload('EN', e)} />
				</label>
			</div>
		</div>
		<p class="text-[12px] m-0" style="color: var(--text-muted);">
			{i18n.dict.profile.baseCvsGuarantee}
		</p>

		{#if baseCvs.length > 0}
			<div class="grid grid-cols-1 md:grid-cols-2 gap-3 mt-1">
				{#each baseCvs as cv (cv.id)}
					<div class="surface-elevated p-4 flex flex-col gap-1.5">
						<div class="flex items-center justify-between gap-2">
							<span class="text-[13px] font-semibold truncate">{cv.filename}</span>
							<StatusBadge tone="evidence" label={cv.language} mono />
						</div>
						<span class="font-mono-tech text-[11px] truncate" style="color: var(--text-muted);">
							SHA-256: {cv.sha256}
						</span>
					</div>
				{/each}
			</div>
		{/if}
	</section>

	<section class="surface-card p-5 flex flex-col gap-3">
		<h3 class="text-[15px] font-semibold m-0">{i18n.dict.profile.evidenceTitle}</h3>
		{#if evidenceItems.length === 0}
			<EmptyState
				title={i18n.dict.profile.emptyEvidenceTitle}
				description={i18n.dict.profile.emptyEvidenceDesc}
			>
				{#snippet icon()}
					<UserCheck size={20} strokeWidth={1.5} />
				{/snippet}
			</EmptyState>
		{:else}
			<div class="overflow-x-auto">
				<table class="w-full min-w-[700px] border-collapse text-left text-[13px]">
					<thead>
						<tr
							class="border-b text-[11px] uppercase"
							style="border-color: var(--border-subtle); color: var(--text-muted);"
						>
							<th class="py-2 px-3">ID</th>
							<th class="py-2 px-3">Excerpt</th>
							<th class="py-2 px-3">Origin</th>
							<th class="py-2 px-3 text-right">Status</th>
						</tr>
					</thead>
					<tbody>
						{#each evidenceItems as item (item.id)}
							<tr class="border-b last:border-b-0" style="border-color: var(--border-subtle);">
								<td class="py-2.5 px-3">
									<StatusBadge tone="evidence" label={`[${item.id}]`} mono />
								</td>
								<td class="py-2.5 px-3">{item.excerpt}</td>
								<td class="py-2.5 px-3 text-[12px]" style="color: var(--text-secondary);">
									{item.origin === 'BASE_CV'
										? i18n.dict.profile.originBase
										: i18n.dict.profile.originUser}
									· {item.sourceLanguage} p.{item.sourcePage}
								</td>
								<td class="py-2.5 px-3 text-right">
									{#if item.verifiedByUser}
										<StatusBadge tone="active" label={i18n.dict.profile.approvedBadge} />
									{:else}
										<button
											type="button"
											class="btn-primary text-[12px] py-1 px-2"
											onclick={() => approveEvidence(item.id)}
										>
											<Check size={13} strokeWidth={1.5} />
											{i18n.dict.profile.approveEvidence}
										</button>
									{/if}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</section>
</section>
