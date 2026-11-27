<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		title: string;
		description: string;
		icon?: Snippet;
		action?: Snippet;
	}

	let { title, description, icon, action }: Props = $props();
</script>

<div
	class="surface-card flex flex-col items-center justify-center text-center px-6 py-10 gap-3"
	role="status"
>
	{#if icon}
		<div
			class="flex h-10 w-10 items-center justify-center rounded-lg"
			style="background-color: var(--bg-elevated); color: var(--text-muted);"
			aria-hidden="true"
		>
			{@render icon()}
		</div>
	{/if}
	<h3 class="text-[15px] font-semibold" style="color: var(--text-primary);">{title}</h3>
	<p class="max-w-md text-[13px]" style="color: var(--text-secondary);">{description}</p>
	{#if action}
		<div class="mt-2 flex flex-wrap items-center justify-center gap-2">
			{@render action()}
		</div>
	{/if}
</div>
