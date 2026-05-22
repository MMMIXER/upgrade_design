/**
 * Backend API client for elderly reminder app.
 * Use same host as page when on web to avoid CORS/connection issues.
 *
 * When running on a physical device (Expo Go / Dev Client), 127.0.0.1 points
 * to the device itself, not your computer. Set EXPO_PUBLIC_API_BASE in .env:
 *   EXPO_PUBLIC_API_BASE=http://YOUR_PC_IP:8000
 * e.g. http://10.121.184.43:8000 (replace with your computer's LAN IP).
 */

const getApiBase = (): string => {
  // Allow override for physical device testing (set in .env)
  const override = typeof process !== 'undefined' && process.env?.EXPO_PUBLIC_API_BASE;
  if (override && typeof override === 'string' && override.trim()) {
    return override.trim().replace(/\/$/, '');
  }
  if (typeof window !== 'undefined' && window.location?.hostname) {
    return `http://${window.location.hostname}:8000`;
  }
  return 'http://127.0.0.1:8000';
};

export type UserProfile = {
  name: string;
  age: number;
  gender: string;
  health_conditions?: string[];
  habits?: string[];
};

export type GenerateReminderResponse = {
  reminder_text: string;
  scene: string;
  personalized_tags: string[];
  suggestion: string;
  audio_url: string;

  // Structured scheduling info (for auto scheduling)
  has_time: boolean;
  parsed_time_text: string;
  parsed_time_24h: string;
  suggested_repeat_type: string;
  can_auto_create_reminder: boolean;

  /** Short health tip from LLM or rule fallback. */
  health_tip?: string;
  /** "llm" or "fallback_rule" - where the reminder was generated. */
  generation_source?: string;
  style_tags?: string[];
  /** Profiling: seconds (from backend time.perf_counter). */
  total_time?: number;
  generation_time?: number;
  tts_time?: number;
};

export type GenerateReminderRequest = {
  user_request: string;
  scene: string;
  reminder_time: string;
  repeat_type: string;
  user_profile: UserProfile;
  prefer_llm_first?: boolean;
};

export type ReminderItem = {
  id: string;
  source_side?: 'elder' | 'family';
  scene: string;
  user_request: string;
  reminder_text: string;
  reminder_time: string;
  repeat_type: string;
  created_at: string;
  target_user_type: string;
  user_profile?: UserProfile | null;
};

export type ReminderCreateRequest = {
  source_side?: 'elder' | 'family';
  scene: string;
  user_request: string;
  reminder_text: string;
  reminder_time: string;
  repeat_type: string;
  user_profile: UserProfile;
  target_user_type?: string;
};

const DEFAULT_USER_PROFILE: UserProfile = {
  name: '张爷爷',
  age: 70,
  gender: '男',
  health_conditions: [],
  habits: [],
};

/**
 * Call POST /generate_reminder. All fields required.
 *
 * @param request - user_request, scene, reminder_time, repeat_type, user_profile
 * @returns reminder_text, scene, personalized_tags, suggestion, audio_url
 */
export async function generateReminder(
  request: GenerateReminderRequest
): Promise<GenerateReminderResponse> {
  const API_BASE = getApiBase();
  const url = `${API_BASE}/generate_reminder`;
  const body = {
    user_request: request.user_request,
    scene: request.scene,
    reminder_time: request.reminder_time,
    repeat_type: request.repeat_type,
    user_profile: request.user_profile,
    prefer_llm_first: request.prefer_llm_first ?? false,
  };

  let res: Response;
  try {
    res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    throw new Error(`无法连接后端 (${url})：${msg}`);
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    const detail = typeof err.detail === 'string' ? err.detail : err.detail?.[0]?.msg;
    throw new Error(detail || `请求失败: ${res.status}`);
  }

  const data = await res.json();
  return {
    reminder_text: data.reminder_text,
    scene: data.scene ?? 'general',
    personalized_tags: data.personalized_tags ?? [],
    suggestion: data.suggestion ?? '',
    audio_url: data.audio_url ? `${API_BASE}${data.audio_url}` : '',

    has_time: data.has_time ?? false,
    parsed_time_text: data.parsed_time_text ?? '',
    parsed_time_24h: data.parsed_time_24h ?? '',
    suggested_repeat_type: data.suggested_repeat_type ?? 'once',
    can_auto_create_reminder: data.can_auto_create_reminder ?? false,

    health_tip: data.health_tip ?? '',
    generation_source: data.generation_source ?? 'fallback_rule',
  };
}

export async function listReminders(): Promise<ReminderItem[]> {
  const API_BASE = getApiBase();
  const res = await fetch(`${API_BASE}/reminders`);
  if (!res.ok) throw new Error(`请求失败: ${res.status}`);
  const data = await res.json();
  return Array.isArray(data) ? data : [];
}

export async function createReminder(
  request: ReminderCreateRequest
): Promise<ReminderItem> {
  const API_BASE = getApiBase();
  const res = await fetch(`${API_BASE}/reminders`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      ...request,
      target_user_type: request.target_user_type ?? 'elderly',
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    const detail = typeof err.detail === 'string' ? err.detail : err.detail?.[0]?.msg;
    throw new Error(detail || `请求失败: ${res.status}`);
  }
  return res.json();
}

/**
 * Delete a reminder by id. Calls DELETE /reminders/{id}.
 */
export async function deleteReminder(reminderId: string): Promise<void> {
  const API_BASE = getApiBase();
  const res = await fetch(`${API_BASE}/reminders/${reminderId}`, { method: 'DELETE' });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    const detail = typeof err.detail === 'string' ? err.detail : err.detail?.[0]?.msg;
    throw new Error(detail || `删除失败: ${res.status}`);
  }
}

/**
 * Upload audio file to backend ASR and get back recognized text.
 *
 * Flow:
 * 1. Try POST /asr (real ASR, Aliyun if configured).
 * 2. If /asr fails or returns no text, optionally retry /asr_placeholder.
 *
 * Uses FormData: on web with blob URLs we fetch the blob first;
 * on native we append { uri, type, name }.
 *
 * @param audioUri - Local file URI from recording (or blob URL on web)
 * @returns Recognized text from backend
 */
export async function asrPlaceholder(audioUri: string): Promise<string> {
  const API_BASE = getApiBase();
  const asrUrl = `${API_BASE}/asr`;
  const placeholderUrl = `${API_BASE}/asr_placeholder`;

  // Build multipart/form-data body with the recorded audio file.
  const formData = new FormData();
  const isWebBlob = typeof window !== 'undefined' && audioUri.startsWith('blob:');
  if (isWebBlob) {
    // Web: blob URL must be fetched to get the actual blob, then append to FormData.
    const response = await fetch(audioUri);
    const blob = await response.blob();
    formData.append('file', blob, 'recording.webm');
  } else {
    // React Native: append file by URI. Server expects form field name "file".
    formData.append('file', {
      uri: audioUri,
      // On native we record as WAV/PCM 16kHz for better ASR compatibility.
      type: 'audio/wav',
      name: 'recording.wav',
    } as unknown as Blob);
  }

  // Helper to call a given URL and parse a JSON body.
  const postForm = async (url: string): Promise<any> => {
    const res = await fetch(url, {
      method: 'POST',
      body: formData,
      // Do not set Content-Type; let fetch set multipart/form-data with boundary.
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const detail = typeof err.detail === 'string' ? err.detail : err.detail?.[0]?.msg;
      if (res.status === 405) {
        throw new Error('语音识别接口返回 405，请确认后端已启动且未将接口误当作静态路径');
      }
      throw new Error(detail || `语音识别请求失败: ${res.status}`);
    }
    return res.json();
  };

  // 1. Try real ASR first: POST /asr
  try {
    const data = await postForm(asrUrl);
    // /asr returns { success, recognized_text, engine, error? }
    if (data && data.success && typeof data.recognized_text === 'string' && data.recognized_text.trim()) {
      return data.recognized_text.trim();
    }
    // If success is false or text is empty, fall through to placeholder.
  } catch (e) {
    // Swallow here and fall back to placeholder API; caller will see final error if that also fails.
    console.warn('Real ASR (/asr) failed, will try /asr_placeholder:', e);
  }

  // 2. Fallback: POST /asr_placeholder (old behavior)
  const placeholderRes = await postForm(placeholderUrl);
  const text = placeholderRes?.text;
  if (typeof text !== 'string') {
    throw new Error('语音识别返回格式异常');
  }
  return text;
}

export { DEFAULT_USER_PROFILE };
