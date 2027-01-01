<script>
	import { BookOpen } from '@lucide/svelte';

	let { book, onclick } = $props();
</script>

<button class="book-card" {onclick}>
	{#if book.cover}
		<img class="card-cover" src={book.cover} alt="" loading="lazy" />
	{:else}
		<span class="card-cover"><BookOpen size={32} strokeWidth={1.5} /></span>
	{/if}
	<span class="card-title" title={book.name}>{book.name}</span>
	{#if book.read_date}<span class="card-date">{book.read_date}</span>{/if}
</button>

<style>
	.book-card {
		display: flex;
		flex-direction: column;
		gap: 4px;
		min-width: 0;
		padding: 0;
		border: none;
		background: none;
		text-align: left;
		cursor: pointer;
	}

	.card-cover {
		display: flex;
		align-items: center;
		justify-content: center;
		width: 100%;
		aspect-ratio: 2 / 3;
		object-fit: cover;
		border-radius: 4px;
		background: var(--bg-tertiary);
		color: var(--text-tertiary);
		box-shadow: var(--shadow-sm);
		transition:
			box-shadow 0.15s,
			transform 0.1s;
	}

	.book-card:hover .card-cover {
		transform: translateY(-2px);
		box-shadow: var(--shadow-md);
	}

	.card-title {
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		overflow: hidden;
		overflow-wrap: anywhere;
		font-size: 0.8rem;
		color: var(--text-primary);
	}

	.card-date {
		font-size: 0.6rem;
		color: var(--text-tertiary);
	}
</style>
