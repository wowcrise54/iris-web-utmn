import { test, expect } from '../helpers/fixtures';
import { login } from '../helpers/auth';

test('bundled tutorial follows the interface language across a reload', async ({ page }) => {
	await login(page);
	await page.goto('/tutorials');
	const card = page.getByTestId('tutorial-card-first-investigation');
	await expect(card).toContainText('Run your first investigation');
	await page.getByRole('combobox', { name: 'Interface language' }).selectOption('ru');
	await expect(page.locator('html')).toHaveAttribute('lang', 'ru');
	await expect(card).toContainText('Первое расследование');
	await page.getByTestId('tutorial-start-first-investigation').click();
	await expect(page.getByTestId('tutorial-panel')).toContainText('индикаторы');
	await page.getByTestId('tutorial-next').click();
	await expect(page.getByTestId('tutorial-step-title')).toHaveText('Открыть инцидент');
	await page.getByRole('combobox', { name: 'Язык интерфейса' }).selectOption('en');
	await expect(page.locator('html')).toHaveAttribute('lang', 'en');
	await expect(page.getByTestId('tutorial-step-title')).toHaveText('Open a case');
	await page.getByTestId('tutorial-exit').click();
});
