<script lang="ts">
	import type { Snippet } from 'svelte';
	import { X } from 'lucide-svelte';
	import { i18n } from '$i18n/index.svelte';

	interface Props {
		open: boolean;
		title: string;
		description?: string;
		onClose: () => void;
		children: Snippet;
		footer?: Snippet;
	}

	let { open, title, description, onClose, children, footer }: Props = $props();

	function handleKeydown(event: KeyboardEvent) {
		if (open && event.key === 'Escape') {
			onClose();
		}
	}
</script>

<svelte:window onkeydown={handleKeydown} />

{#if open}
	<div
		class="fixed inset-0 z-50 flex items-center justify-center p-4"
		style="background-color: rgb(15 23 42 / 0.55); backdrop-filter: blur(2px);"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) onClose();
		}}
	>
		<div
			role="dialog"
			aria-modal="true"
			aria-labelledby="modal-title"
			class="surface-card w-full max-w-xl rounded-xl overflow-hidden flex flex-col max-h-[90dvh]"
			style="box-shadow: var(--overlay-shadow);"
		>
			<div
				class="flex items-start justify-between gap-4 px-5 py-4 border-b"
				style="border-color: var(--border-subtle);"
			>
				<div>
					<h2 id="modal-title" class="text-[16px] font-semibold" style="color: var(--text-primary);">
						{title}
					</h2>
					{#if description}
						<p class="mt-1 text-[13px]" style="color: var(--text-secondary);">{description}</p>
					{/if}
				</div>
				<button
					type="button"
					class="btn-secondary p-1.5"
					onclick={onClose}
					aria-label={i18n.dict.app.close}
				>
					<X size={16} strokeWidth={1.5} />
				</button>
			</div>

			<div class="overflow-y-auto px-5 py-4 flex-1">
				{@render children()}
			</div>

			{#if footer}
				<div
					class="flex items-center justify-end gap-2 px-5 py-3 border-t"
					style="border-color: var(--border-subtle); background-color: var(--bg-elevated);"
				>
					{@render footer()}
				</div>
			{/if}
		</div>
	</div>
{/if}
