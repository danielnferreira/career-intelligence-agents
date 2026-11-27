<script lang="ts">
	import { AlertTriangle, RefreshCw, Copy, Check } from 'lucide-svelte';
	import { i18n } from '$i18n/index.svelte';

	interface Props {
		title: string;
		message: string;
		correlationId?: string | null;
		disconnected?: boolean;
		onRetry?: () => void;
	}

	let { title, message, correlationId = null, disconnected = false, onRetry }: Props = $props();
	let copied = $state(false);

	async function copyId() {
		if (!correlationId || typeof navigator === 'undefined' || !navigator.clipboard) return;
		await navigator.clipboard.writeText(correlationId);
		copied = true;
		setTimeout(() => {
			copied = false;
		}, 2000);
	}
</script>

<div
	role="alert"
	class="flex flex-wrap items-start justify-between gap-3 rounded-lg border px-4 py-3"
	style={disconnected
		? 'background-color: var(--status-warning-bg); color: var(--status-warning-text); border-color: var(--status-warning-border);'
		: 'background-color: var(--status-closed-bg); color: var(--status-closed-text); border-color: var(--status-closed-border);'}
>
	<div class="flex items-start gap-3 min-w-0">
		<AlertTriangle size={18} strokeWidth={1.5} class="mt-0.5 shrink-0" aria-hidden="true" />
		<div class="min-w-0">
			<p class="text-[13px] font-semibold">{title}</p>
			<p class="text-[13px] opacity-90">{message}</p>
			{#if correlationId}
				<div class="mt-1 flex items-center gap-2 text-[11px] font-mono-tech opacity-85">
					<span>{i18n.dict.app.correlationId}: {correlationId}</span>
					<button
						type="button"
						onclick={copyId}
						class="inline-flex items-center gap-1 underline cursor-pointer bg-transparent border-0 p-0 text-inherit"
						aria-label={i18n.dict.app.correlationId}
					>
						{#if copied}
							<Check size={12} strokeWidth={1.5} />
						{:else}
							<Copy size={12} strokeWidth={1.5} />
						{/if}
					</button>
				</div>
			{/if}
		</div>
	</div>
	{#if onRetry}
		<button type="button" class="btn-secondary shrink-0" onclick={onRetry}>
			<RefreshCw size={14} strokeWidth={1.5} aria-hidden="true" />
			{i18n.dict.app.retry}
		</button>
	{/if}
</div>
