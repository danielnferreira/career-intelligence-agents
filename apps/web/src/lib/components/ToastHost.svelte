<script lang="ts">
	import { X } from 'lucide-svelte';
	import { toast } from '$stores/toast.svelte';
	import { i18n } from '$i18n/index.svelte';
</script>

<div
	class="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm w-full pointer-events-none"
	aria-live="polite"
	aria-atomic="true"
>
	{#each toast.items as item (item.id)}
		<div
			class="pointer-events-auto flex items-start justify-between gap-3 rounded-lg border px-4 py-3 text-[13px]"
			style={item.variant === 'success'
				? 'background-color: var(--status-active-bg); color: var(--status-active-text); border-color: var(--status-active-border); box-shadow: var(--overlay-shadow);'
				: item.variant === 'error'
					? 'background-color: var(--status-closed-bg); color: var(--status-closed-text); border-color: var(--status-closed-border); box-shadow: var(--overlay-shadow);'
					: 'background-color: var(--bg-surface); color: var(--text-primary); border-color: var(--border-strong); box-shadow: var(--overlay-shadow);'}
		>
			<div class="min-w-0">
				<p class="font-medium">{item.message}</p>
				{#if item.href && item.linkLabel}
					<a href={item.href} class="mt-1 inline-block text-[12px] font-semibold underline">
						{item.linkLabel}
					</a>
				{/if}
			</div>
			<button
				type="button"
				onclick={() => toast.dismiss(item.id)}
				class="bg-transparent border-0 p-0.5 cursor-pointer text-inherit opacity-75 hover:opacity-100"
				aria-label={i18n.dict.app.close}
			>
				<X size={14} strokeWidth={1.5} />
			</button>
		</div>
	{/each}
</div>
