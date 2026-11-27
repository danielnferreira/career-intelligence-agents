<script lang="ts">
	interface Props {
		rows?: number;
		height?: string;
	}

	let { rows = 3, height = '20px' }: Props = $props();
</script>

<div class="flex flex-col gap-2.5" aria-busy="true" aria-live="polite">
	{#each Array.from({ length: rows }) as _, idx (idx)}
		<div class="skeleton-shimmer rounded-md w-full" style="height: {height};"></div>
	{/each}
</div>
