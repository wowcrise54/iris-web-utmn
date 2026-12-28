import { readFileSync, readdirSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';
import { parse } from 'svelte/compiler';

const srcRoot = join(process.cwd(), 'src');

function svelteFiles(dir: string): string[] {
	return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
		const path = join(dir, entry.name);
		return entry.isDirectory() ? svelteFiles(path) : entry.name.endsWith('.svelte') ? [path] : [];
	});
}

// Only the properties visited on Svelte's legacy AST and nested ESTree nodes.
interface NodeView {
	type?: string;
	name?: string;
	callee?: NodeView;
	data?: string;
	value?: unknown;
	object?: unknown;
	consequent?: unknown;
	alternate?: unknown;
	start?: number;
	end?: number;
	children?: unknown;
	attributes?: NodeView[];
	expression?: NodeView;
}

function isNode(node: unknown): node is NodeView {
	return !!node && typeof node === 'object';
}

function hasUntranslatedText(node: unknown): boolean {
	if (!isNode(node)) return false;
	if (node.type === 'CallExpression' && node.callee?.name === 'irisT') return false;
	if (node.type === 'Text') return /[A-Za-z]/.test(node.data ?? '');
	if (node.type === 'Literal' && typeof node.value === 'string') return /[A-Za-z]/.test(node.value);
	if (node.type === 'TemplateElement')
		return /[A-Za-z]/.test((node.value as { cooked?: string }).cooked ?? '');
	// Conditions and computed property names are identifiers, not displayed text.
	if (node.type === 'MemberExpression') return hasUntranslatedText(node.object);
	if (node.type === 'ConditionalExpression') {
		return hasUntranslatedText(node.consequent) || hasUntranslatedText(node.alternate);
	}
	return Object.values(node).some(hasUntranslatedText);
}

type LabelKind = 'title' | 'message' | 'aria-label' | 'ariaLabel';

// The release adds hundreds of components. Parse each matching file once.
function scanLabels() {
    const failures: Record<LabelKind, string[]> = {
        title: [], message: [], 'aria-label': [], ariaLabel: []
    };
	for (const file of svelteFiles(srcRoot)) {
		const source = readFileSync(file, 'utf8');
		if (!/(?:<title|message|aria-label|ariaLabel)/.test(source)) continue;
		const visit = (node: unknown) => {
			if (!isNode(node)) return;
			const kind = node.name as LabelKind;
            if (Object.hasOwn(failures, kind) && (kind === 'title' || node.type === 'Attribute')) {
				if (hasUntranslatedText(kind === 'title' ? node.children : node.value)) {
					failures[kind].push(`${relative(srcRoot, file)}: ${source.slice(node.start, node.end).trim()}`);
				}
			}
			Object.values(node).forEach(visit);
		};
		visit(parse(source).html);
	}
	return failures;
}

let labels: ReturnType<typeof scanLabels>;
function untranslatedNodes(kind: LabelKind) {
    labels ??= scanLabels();
    return labels[kind];
}

describe('localization source guards', () => {
	it('catches an untranslated fragment even when another fragment uses irisT', () => {
		const check = (title: string) => hasUntranslatedText(parse(`<title>${title}</title>`).html);
		expect(check('Dashboard {irisT("Settings", locale)}')).toBe(true);
		expect(check('{name ?? "Dashboard"} {irisT("Settings", locale)}')).toBe(true);
		expect(check('{name} — {irisT("Settings", locale)}')).toBe(false);
	});
	it('routes every static page title fragment through irisT', () => {
		expect(untranslatedNodes('title')).toEqual([]);
	}, 30000);
	it('routes static confirmation message fragments through irisT', () => {
		expect(untranslatedNodes('message')).toEqual([]);
	});
	it('routes static aria label fragments through irisT while allowing data-only labels', () => {
		expect([...untranslatedNodes('aria-label'), ...untranslatedNodes('ariaLabel')]).toEqual([]);
	});
	it('describes every selected ID even when its alert object is missing from the cache', () => {
		const source = readFileSync(join(srcRoot, 'routes/(app)/alerts/+page.svelte'), 'utf8');
		const findDialog = (node: unknown): NodeView | undefined => {
			if (!isNode(node)) return undefined;
			if (
				node.name === 'ConfirmationDialog' &&
				node.attributes?.some(
					(attribute) =>
						attribute.type === 'Binding' && attribute.expression?.name === 'showConfirmDelete'
				)
			)
				return node;
			return Object.values(node).map(findDialog).find(Boolean);
		};
		const dialog = findDialog(parse(source).html);
		const message = dialog?.attributes?.find((attribute) => attribute.name === 'message')?.value;
		const expression =
			Array.isArray(message) && isNode(message[0]) ? message[0].expression : undefined;
		if (!expression) throw new Error('Missing delete confirmation message');
		const render = new Function(
			'getSelectedCount',
			'getSelectedAlerts',
			'irisT',
			'$irisLocale',
			`return (${source.slice(expression.start, expression.end)});`
		);
		expect(
			render(
				() => 2,
				() => [{}],
				(text: string) => text,
				'en'
			)
		).toContain('selected alerts');
		expect(
			render(
				() => 1,
				() => [],
				(text: string) => text,
				'en'
			)
		).toContain('selected alert and');
	});
});
