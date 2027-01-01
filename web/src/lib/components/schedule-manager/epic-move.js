// 카드를 열에 놓았을 때. 저장이 실패하면 throw하고 epic은 그대로라 원래 열에 남는다.
export async function moveEpic(epic, status, save) {
	if (!epic || epic.status === status) return false;
	await save(epic.id, { status });
	return true;
}
