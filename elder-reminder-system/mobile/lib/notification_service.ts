/**
 * Simple notification service for the Elder Reminder app.
 *
 * This file centralizes all notification-related helpers so that
 * screens (like the family tab) can easily:
 * - request notification permissions
 * - schedule reminder notifications
 * - cancel one or all scheduled notifications
 *
 * We use expo-notifications under the hood.
 */

import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';
import { parseReminderTime } from './schedule';

/**
 * Minimal shape of a reminder needed for scheduling.
 * You can import this type where needed and make sure your
 * reminder objects provide these fields.
 */
export type ReminderForNotification = {
  id: string;
  reminder_time: string;
  repeat_type: string; // "once" | "daily" | "weekly"
  created_at: string;
  reminder_text: string;
};

/**
 * Request notification permission from the user.
 *
 * - If permission is already granted, this does nothing.
 * - If not, it shows the system permission dialog.
 * - Returns true if permission is granted, otherwise false.
 */
export async function requestNotificationPermission(): Promise<boolean> {
  const existing = await Notifications.getPermissionsAsync();
  let finalStatus = existing.status;

  console.log('[Notify] Existing permission status:', existing);

  if (finalStatus !== 'granted') {
    const req = await Notifications.requestPermissionsAsync();
    finalStatus = req.status;
    console.log('[Notify] Request permission result:', req);
  }

  if (finalStatus !== 'granted') {
    console.warn('通知权限未授予，后续提醒通知可能不会显示。');
    return false;
  }

  return true;
}

/**
 * Build a trigger object for expo-notifications based on
 * reminder_time and repeat_type.
 *
 * For simplicity:
 * - "once": use a specific Date
 * - "daily": use CALENDAR trigger with hour/minute + repeats
 * - "weekly": CALENDAR trigger with weekday + hour/minute + repeats
 * - Fallback: fire once in 5 seconds
 */
function buildTrigger(reminder: ReminderForNotification): Notifications.NotificationTriggerInput {
  const parsed = parseReminderTime(reminder.reminder_time);
  const now = new Date();

  console.log('[Notify] Build trigger for reminder:', {
    reminder,
    now: now.toISOString(),
    parsed,
  });

  if (parsed) {
    const { hour24, minute } = parsed;

    // Android 当前 SDK 不支持 calendar 类型触发器，
    // 为保证“到点提醒”，在 Android 上一律计算“距离下一次触发时间的秒数”，
    // 用 TIME_INTERVAL + repeats:false，仅触发一次。
    const isAndroid = Platform.OS === 'android';

    if (reminder.repeat_type === 'once') {
      // 语义设定为“最近一次的这个时刻”：
      // - 如果今天的这个时刻还没到，就用今天
      // - 如果今天已经过了，就用明天同一时间（大约 24 小时后）
      let target = new Date(
        now.getFullYear(),
        now.getMonth(),
        now.getDate(),
        hour24,
        minute
      );
      if (target <= now) {
        target = new Date(target.getTime() + 24 * 60 * 60 * 1000);
      }
      console.log('[Notify] Once trigger DATE target:', target.toISOString());

      if (isAndroid) {
        // 计算距离目标时间的秒数，使用 TIME_INTERVAL 触发一次
        const diffMs = target.getTime() - now.getTime();
        const seconds = Math.max(5, Math.round(diffMs / 1000));
        console.log('[Notify] Android once TIME_INTERVAL seconds:', seconds);
        return {
          type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,
          seconds,
          repeats: false,
        };
      }

      return {
        type: Notifications.SchedulableTriggerInputTypes.DATE,
        date: target,
      };
    }

    if (reminder.repeat_type === 'daily') {
      console.log('[Notify] Daily trigger hour/minute:', { hour24, minute });

      if (isAndroid) {
        // 计算“下一次该几点几分”的时间点（今天或明天），然后只触发一次
        const today = new Date(
          now.getFullYear(),
          now.getMonth(),
          now.getDate(),
          hour24,
          minute
        );
        let target = today;
        if (target <= now) {
          target = new Date(today.getTime() + 24 * 60 * 60 * 1000);
        }
        const diffMs = target.getTime() - now.getTime();
        const seconds = Math.max(5, Math.round(diffMs / 1000));
        console.log('[Notify] Android daily TIME_INTERVAL seconds until next time:', {
          target: target.toISOString(),
          seconds,
        });
        return {
          type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,
          seconds,
          repeats: false,
        };
      }

      return {
        type: Notifications.SchedulableTriggerInputTypes.CALENDAR,
        hour: hour24,
        minute,
        repeats: true,
      };
    }

    if (reminder.repeat_type === 'weekly') {
      const created = new Date(reminder.created_at);
      const jsDow = created.getDay(); // 0 (Sun) - 6 (Sat)
      const expoWeekday = jsDow === 0 ? 1 : jsDow + 1; // Expo: 1=Sun ... 7=Sat
      console.log('[Notify] Weekly trigger weekday/hour/minute:', {
        created: created.toISOString(),
        jsDow,
        expoWeekday,
        hour24,
        minute,
      });

      if (isAndroid) {
        // 计算“下一次同星期几、同时间点”的时间（本周或下周），然后只触发一次
        const targetDow = created.getDay();
        let target = new Date(
          now.getFullYear(),
          now.getMonth(),
          now.getDate(),
          hour24,
          minute
        );
        let safety = 0;
        while ((target <= now || target.getDay() !== targetDow) && safety < 14) {
          target = new Date(
            target.getFullYear(),
            target.getMonth(),
            target.getDate() + 1,
            hour24,
            minute
          );
          safety += 1;
        }
        const diffMs = target.getTime() - now.getTime();
        const seconds = Math.max(5, Math.round(diffMs / 1000));
        console.log('[Notify] Android weekly TIME_INTERVAL seconds until next time:', {
          target: target.toISOString(),
          seconds,
        });
        return {
          type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,
          seconds,
          repeats: false,
        };
      }

      return {
        type: Notifications.SchedulableTriggerInputTypes.CALENDAR,
        weekday: expoWeekday,
        hour: hour24,
        minute,
        repeats: true,
      };
    }
  }

  // Fallback: if parsing failed or repeat_type is unknown,
  // schedule a one-off notification in 5 seconds.
  return {
    type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,
    seconds: 5,
    repeats: false,
  };
}

/**
 * Schedule a local notification for a reminder.
 *
 * Returns the notificationId string, which you can later use to cancel.
 */
export async function scheduleReminderNotification(
  reminder: ReminderForNotification
): Promise<string | null> {
  try {
    const trigger = buildTrigger(reminder);
    console.log('[Notify] Scheduling notification with trigger:', trigger);

    const notificationId = await Notifications.scheduleNotificationAsync({
      content: {
        title: '长辈提醒',
        body: reminder.reminder_text || '请查看提醒内容。',
        // 设置 App 图标角标数字，这里简单固定为 1（示例用）
        badge: 1,
        // Put the backend reminder id into the data payload
        // so we can find it when the user taps the notification.
        data: { reminderId: reminder.id },
      },
      trigger,
    });

    console.log('[Notify] Scheduled notification id:', notificationId);
    return notificationId;
  } catch (e) {
    console.warn('Failed to schedule reminder notification:', e);
    return null;
  }
}

/**
 * Cancel a single scheduled notification by its notificationId.
 */
export async function cancelReminderNotification(notificationId: string): Promise<void> {
  try {
    await Notifications.cancelScheduledNotificationAsync(notificationId);
  } catch (e) {
    console.warn('Failed to cancel reminder notification:', e);
  }
}

/**
 * Cancel all scheduled notifications for the app.
 *
 * Use this carefully: it clears every scheduled notification,
 * not just reminders.
 */
export async function cancelAllReminderNotifications(): Promise<void> {
  try {
    await Notifications.cancelAllScheduledNotificationsAsync();
  } catch (e) {
    console.warn('Failed to cancel all reminder notifications:', e);
  }
}

