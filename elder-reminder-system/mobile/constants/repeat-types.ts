/**
 * Repeat type values and labels for reminders.
 * Backend only accepts: once, daily, weekly.
 */

export const REPEAT_VALUES = ['once', 'daily', 'weekly'] as const;
export type RepeatType = (typeof REPEAT_VALUES)[number];

export const REPEAT_LABELS: Record<string, string> = {
  once: '一次',
  daily: '每天',
  weekly: '每周',
};

/** Helper text to show in UI explaining each repeat type. */
export const REPEAT_HELPER_TEXT =
  '一次：仅此一次；每天：每天重复；每周：每周重复。';
