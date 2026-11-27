<script lang="ts">
 import { toast } from '$stores/toast.svelte';
 import { openResume } from "$graphql/http";
	import { onMount } from 'svelte';
	import { FolderArchive, Download, FileDiff } from 'lucide-svelte';
	import { executeGraphQL } from '$graphql/client';
	import { RESUMES_QUERY } from '$graphql/queries';
	import type { TailoredResumeVersion } from '$graphql/contracts-placeholder';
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
	let resumes = $state<TailoredResumeVersion[]>([]);

	async function loadResumes() {
		loading = true;
		error = null;
		disconnected = false;
		const res = await executeGraphQL<{ tailoredResumes: TailoredResumeVersion[] }>(RESUMES_QUERY);
		correlationId = res.correlationId;
		if (res.ok && res.data) {
			resumes = res.data.tailoredResumes;
		} else {
			resumes = [];
			disconnected = res.disconnected;
			error = res.error;
		}
		loading = false;
	}

	onMount(() => {
		loadResumes();
	});
</script>

<svelte:head>
	<title>{i18n.dict.resumes.title} — {i18n.dict.app.name}</title>
</svelte:head>

<div class="flex flex-col gap-4">
	<div>
		<h2 class="text-[24px] leading-[32px] font-semibold tracking-tight">
			{i18n.dict.resumes.title}
		</h2>
		<p class="text-[13px] mt-0.5" style="color: var(--text-secondary);">
			{i18n.dict.resumes.subtitle}
		</p>
	</div>

	{#if error}
		<ErrorBanner
			title={disconnected ? i18n.dict.app.apiDisconnectedTitle : error}
			message={disconnected ? i18n.dict.app.apiDisconnectedDesc : error}
			{correlationId}
			{disconnected}
			onRetry={loadResumes}
		/>
	{/if}

	{#if loading}
		<div class="surface-card p-5">
			<LoadingSkeleton rows={5} height="44px" />
		</div>
	{:else if resumes.length === 0}
		<EmptyState title={i18n.dict.resumes.emptyTitle} description={i18n.dict.resumes.emptyDesc}>
			{#snippet icon()}
				<FolderArchive size={20} strokeWidth={1.5} />
			{/snippet}
			{#snippet action()}
				<a href="/opportunities" class="btn-primary no-underline">
					{i18n.dict.nav.opportunities}
				</a>
			{/snippet}
		</EmptyState>
	{:else}
		<div class="surface-card overflow-x-auto">
			<table class="w-full min-w-[920px] border-collapse text-left text-[13px]">
				<thead>
					<tr
						class="border-b text-[11px] font-semibold uppercase tracking-wider"
						style="background-color: var(--bg-elevated); border-color: var(--border-subtle); color: var(--text-muted);"
					>
						<th class="px-4 py-2.5">{i18n.dict.resumes.colFilename}</th>
						<th class="px-3 py-2.5">{i18n.dict.resumes.colOpportunity}</th>
						<th class="px-3 py-2.5">{i18n.dict.resumes.colVersion}</th>
						<th class="px-3 py-2.5">{i18n.dict.resumes.colQa}</th>
						<th class="px-3 py-2.5">{i18n.dict.resumes.colApproval}</th>
						<th class="px-3 py-2.5">{i18n.dict.resumes.colStorageKey}</th>
						<th class="px-4 py-2.5 text-right">{i18n.dict.resumes.colActions}</th>
					</tr>
				</thead>
				<tbody>
					{#each resumes as item (item.id)}
						<tr class="border-b last:border-b-0" style="border-color: var(--border-subtle);">
							<td class="px-4 py-3 font-mono-tech text-[12px] font-semibold">
								{item.officialFilename}
							</td>
							<td class="px-3 py-3">
								<a
									href="/opportunities/{item.jobId}"
									class="font-medium no-underline block"
									style="color: var(--text-primary);"
								>
									{item.jobTitle}
								</a>
								<span class="text-[11px]" style="color: var(--text-muted);">
									{item.company} · job:{item.jobId.slice(0, 8)}
								</span>
							</td>
							<td class="px-3 py-3 font-mono-tech text-[12px]">
								v{item.versionNumber} · {item.language}
								<span class="block text-[11px]" style="color: var(--text-muted);">
									{formatDateTime(item.createdAt, i18n.locale)}
								</span>
							</td>
							<td class="px-3 py-3">
								<div class="flex flex-wrap gap-1">
									<StatusBadge
										tone={item.factQaStatus === 'PASSED' ? 'active' : 'closed'}
										label={`Fact: ${item.factQaStatus}`}
										mono
									/>
									<StatusBadge
										tone={item.visualQaStatus === 'PASSED' ? 'active' : 'closed'}
										label={`Visual: ${item.visualQaStatus}`}
										mono
									/>
								</div>
							</td>
							<td class="px-3 py-3">
								<StatusBadge
									tone={item.approvalStatus === 'APPROVED'
										? 'active'
										: item.approvalStatus === 'REJECTED'
											? 'closed'
											: 'warning'}
									label={i18n.status(item.approvalStatus)}
								/>
							</td>
							<td
								class="px-3 py-3 font-mono-tech text-[11px] max-w-[180px] truncate"
								style="color: var(--text-muted);"
								title={item.storageObjectKey}
							>
								{item.storageObjectKey}
							</td>
							<td class="px-4 py-3 text-right">
								<div class="inline-flex items-center gap-1.5">
									<a href="/cv-studio?id={item.id}" class="btn-secondary text-[12px] py-1 px-2 no-underline">
										<FileDiff size={13} strokeWidth={1.5} />
										{i18n.dict.resumes.openInStudio}
									</a>
									<button type="button"
          onclick={() => openResume(item.id, item.officialFilename).catch(() => toast.push('DOWNLOAD_FAILED', 'error'))}
          disabled={item.approvalStatus !== 'APPROVED'}
										class="btn-primary text-[12px] py-1 px-2 no-underline {item.approvalStatus !== 'APPROVED'
											? 'pointer-events-none opacity-50'
											: ''}"
									>
										<Download size={13} strokeWidth={1.5} />
										{i18n.dict.resumes.download}
									</button>
								</div>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</div>
