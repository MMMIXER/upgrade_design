/**
 * Shared reminder creation flow helpers (beginner-friendly).
 *
 * Goal:
 * - Avoid duplicating "create reminder record" logic across pages (elder/family).
 * - Reuse the same API function (`createReminder`) that the family page uses.
 *
 * This file is intentionally small and easy to read.
 */

import {
  createReminder,
  type GenerateReminderResponse,
  type ReminderItem,
  type UserProfile,
} from '@/lib/api';

export type RepeatType = 'once' | 'daily' | 'weekly';

function normalizeRepeatType(value: string | undefined, fallback: RepeatType): RepeatType {
  const v = (value ?? '').trim().toLowerCase();
  if (v === 'once' || v === 'daily' || v === 'weekly') return v;
  return fallback;
}

/**
 * If backend parsed a clear time from user_request, create a reminder record automatically.
 *
 * Rules:
 * - Only create when:
 *   - gen.can_auto_create_reminder === true
 *   - gen.has_time === true
 *   - gen.parsed_time_24h is a non-empty "HH:MM" string
 * - Use:
 *   - reminder_text: gen.reminder_text
 *   - reminder_time: gen.parsed_time_24h
 *   - repeat_type: gen.suggested_repeat_type (if valid), otherwise defaultRepeatType
 *
 * Returns:
 * - The created ReminderItem, or null if auto-create conditions are not met.
 */
export async function maybeAutoCreateReminderRecord(params: {
  gen: GenerateReminderResponse;
  scene: string;
  user_request: string;
  user_profile: UserProfile;
  source_side: 'elder' | 'family';
  target_user_type?: string;
  defaultRepeatType?: RepeatType;
}): Promise<ReminderItem | null> {
  const {
    gen,
    scene,
    user_request,
    user_profile,
    source_side,
    target_user_type = 'elderly',
    defaultRepeatType = 'once',
  } = params;

  const parsedTime24h = (gen.parsed_time_24h ?? '').trim();
  const canAutoCreate =
    Boolean(gen.can_auto_create_reminder) && Boolean(gen.has_time) && parsedTime24h.length > 0;

  if (!canAutoCreate) return null;

  const repeatType = normalizeRepeatType(gen.suggested_repeat_type, defaultRepeatType);

  // Reuse the same backend API used by the family page (POST /reminders).
  const saved = await createReminder({
    source_side,
    scene,
    user_request,
    reminder_text: gen.reminder_text,
    reminder_time: parsedTime24h,
    repeat_type: repeatType,
    user_profile,
    target_user_type,
  });

  return saved;
}

