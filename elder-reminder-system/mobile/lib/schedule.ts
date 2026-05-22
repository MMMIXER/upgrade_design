/**
 * Simple scheduling helper: compute next trigger time for display only.
 * No real notification scheduling is implemented.
 */

/** Parsed time from strings like "早上7点" or "下午3点半". */
export interface ParsedTime {
  hour24: number;
  minute: number;
}

const PERIOD_OFFSET: Record<string, number> = {
  早上: 0,
  上午: 0,
  中午: 0,
  下午: 12,
  晚上: 12,
};

/**
 * Parse reminder_time (e.g. "早上7点", "下午3点半") into 24h hour and minute.
 * Returns null if parsing fails.
 */
export function parseReminderTime(reminderTime: string): ParsedTime | null {
  const trimmed = (reminderTime || '').trim();
  // 1）支持“早上7点 / 下午3点半”这类中文格式
  const chineseMatch = trimmed.match(/^(早上|上午|中午|下午|晚上)(\d{1,2})点(半)?$/);
  if (chineseMatch) {
    const [, period, hourStr, half] = chineseMatch;
    let hour = parseInt(hourStr, 10);
    if (hour < 0 || hour > 12) return null;

    const offset = PERIOD_OFFSET[period] ?? 0;
    if (offset === 12 && hour < 12) hour += 12;
    const minute = half ? 30 : 0;
    return { hour24: hour, minute };
  }

  // 2）额外支持“12:35”或“12：35”这类 24 小时制写法
  const numericMatch = trimmed.match(/^(\d{1,2})[:：](\d{2})$/);
  if (!numericMatch) return null;

  const [, hStr, mStr] = numericMatch;
  const hour24 = parseInt(hStr, 10);
  const minute = parseInt(mStr, 10);
  if (hour24 < 0 || hour24 > 23) return null;
  if (minute < 0 || minute > 59) return null;
  return { hour24, minute };
}

/**
 * Get the next trigger time as a short display string.
 *
 * @param reminderTime - e.g. "早上7点", "下午3点半"
 * @param repeatType - "once" | "daily" | "weekly"
 * @param createdAt - ISO date string of when the reminder was created
 * @returns Human-readable string like "下次：明天 07:00" or "仅此一次 · 3月9日 07:00"
 */
export function getNextTriggerTime(
  reminderTime: string,
  repeatType: string,
  createdAt: string
): string {
  const parsed = parseReminderTime(reminderTime);
  if (!parsed) return `设定时间：${reminderTime}`;

  const now = new Date();
  const { hour24, minute } = parsed;

  if (repeatType === 'once') {
    try {
      const created = new Date(createdAt);
      const onceDate = new Date(created.getFullYear(), created.getMonth(), created.getDate(), hour24, minute);
      const month = onceDate.getMonth() + 1;
      const day = onceDate.getDate();
      const timeStr = `${String(hour24).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
      return `仅此一次 · ${month}月${day}日 ${timeStr}`;
    } catch {
      return `仅此一次 · ${reminderTime}`;
    }
  }

  if (repeatType === 'daily') {
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate(), hour24, minute);
    const tomorrow = new Date(today);
    tomorrow.setDate(tomorrow.getDate() + 1);
    const timeStr = `${String(hour24).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
    if (now < today) return `下次：今天 ${timeStr}`;
    return `下次：明天 ${timeStr}`;
  }

  if (repeatType === 'weekly') {
    try {
      const created = new Date(createdAt);
      const targetDow = created.getDay();
      const timeStr = `${String(hour24).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
      const weekdays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
      const dayName = weekdays[targetDow] ?? '';

      let next = new Date(now.getFullYear(), now.getMonth(), now.getDate(), hour24, minute);
      let daysToAdd = 0;
      while (next <= now || next.getDay() !== targetDow) {
        daysToAdd += 1;
        next = new Date(now.getFullYear(), now.getMonth(), now.getDate() + daysToAdd, hour24, minute);
      }
      if (daysToAdd <= 7) return `下次：本周${dayName} ${timeStr}`;
      return `下次：下${dayName} ${timeStr}`;
    } catch {
      return `下次：每周 ${reminderTime}`;
    }
  }

  return `设定时间：${reminderTime}`;
}

/**
 * 计算“从现在开始，到下次提醒时间”的大致时间差，用于提示：
 * 例如：“将会在 1 小时 20 分钟后提醒”
 *
 * - 对 once / daily：下次提醒时间就是“最近的一次该时刻”
 * - 对 weekly：下次提醒时间是“最近的一次该星期几 + 时刻”
 * - 只做前端友好提示，不保证与系统调度百分百精确一致
 */
export function getTimeDiffText(
  reminderTime: string,
  repeatType: string,
  createdAt: string
): string | null {
  const parsed = parseReminderTime(reminderTime);
  if (!parsed) return null;

  const now = new Date();
  const { hour24, minute } = parsed;

  let target: Date | null = null;

  if (repeatType === 'once' || repeatType === 'daily') {
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate(), hour24, minute);
    if (today > now) {
      target = today;
    } else {
      // 明天同一时间
      target = new Date(today.getTime() + 24 * 60 * 60 * 1000);
    }
  } else if (repeatType === 'weekly') {
    try {
      const created = new Date(createdAt);
      const targetDow = created.getDay();
      let cand = new Date(
        now.getFullYear(),
        now.getMonth(),
        now.getDate(),
        hour24,
        minute
      );
      let safety = 0;
      while ((cand <= now || cand.getDay() !== targetDow) && safety < 14) {
        cand = new Date(
          cand.getFullYear(),
          cand.getMonth(),
          cand.getDate() + 1,
          hour24,
          minute
        );
        safety += 1;
      }
      target = cand;
    } catch {
      target = null;
    }
  }

  if (!target || target <= now) {
    return '将会在几秒后提醒';
  }

  const diffMs = target.getTime() - now.getTime();
  const diffMinutesTotal = Math.round(diffMs / 1000 / 60);
  const hours = Math.floor(diffMinutesTotal / 60);
  const minutes = diffMinutesTotal % 60;

  if (hours <= 0 && minutes <= 0) {
    return '将会在几秒后提醒';
  }
  if (hours === 0) {
    return `将会在 ${minutes} 分钟后提醒`;
  }
  if (minutes === 0) {
    return `将会在 ${hours} 小时后提醒`;
  }
  return `将会在 ${hours} 小时 ${minutes} 分钟后提醒`;
}
