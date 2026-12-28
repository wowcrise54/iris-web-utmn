import { describe, expect, it } from 'vitest';
import { TUTORIALS } from '$lib/tutorials';
import { translate } from './translate';

describe('Russian guidance for bundled tutorials', () => {
	it.each(TUTORIALS)('translates $id without losing captured values or code samples', (tutorial) => {
		const messages = [tutorial.title, tutorial.summary, ...tutorial.steps.flatMap((step) => [step.title, step.body])];
		for (const message of messages) {
			if (!message) continue;
			const translated = translate(message, 'ru');
			expect(translated, message).toMatch(/[а-яё]/i);
			const tokens = (s: string) => s.match(/`[^`]+`|\{\w+\}/g)?.sort() ?? [];
			expect(tokens(translated), message).toEqual(tokens(message));
		}
	});
});
