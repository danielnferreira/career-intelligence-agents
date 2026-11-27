class AgentsStatusStore {
	activeCount = $state(0);

	setActive(count: number) {
		this.activeCount = Math.max(0, count);
	}
}

export const agentsStatus = new AgentsStatusStore();
