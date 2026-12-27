import { logger } from '$lib/observability/logger';
/**
 * Utility functions for error handling
 */

/**
 * Safely logs errors without causing additional issues
 */
export function safeLogError(context: string, error: unknown): void {
	try {
		logger.error('operation_failed', error, { stage: context });
	} catch (_loggingError) {
		// Last resort if even logging fails
		logger.error('Failed to log error details');
	}
}

/**
 * Determines if an error is related to CORS
 */
export function isCorsError(error: unknown): boolean {
	if (!error) return false;

	const errorMessage = error instanceof Error ? error.message : String(error);
	return errorMessage.includes('CORS') || (typeof error === 'object' && 'cause' in error && String(error.cause).includes('CORS'));
}

/**
 * The message of a failed API call. v2 errors put it in the JSON body
 * (`{message}`); `res.error` is only set for network failures.
 */
export function apiErrorMessage(
	res: { data?: unknown; error?: { message?: string } },
	fallback: string
): string {
	const data = res.data as { message?: unknown } | string | null | undefined;
	if (data && typeof data === 'object' && typeof data.message === 'string' && data.message) {
		return data.message;
	}
	return res.error?.message || fallback;
}
