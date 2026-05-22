/**
 * Elder tab: text/voice input, generate reminder, play audio, view latest.
 * Large font and buttons for elderly users.
 *
 * Voice input: record audio, then upload to backend ASR
 * (POST /asr with fallback to /asr_placeholder) and fill the
 * text input with the recognized text.
 */

import { AudioModule, RecordingPresets, useAudioPlayer, useAudioRecorder } from 'expo-audio';
import { useCallback, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from 'react-native';

import { ElderlyUI } from '@/constants/elderly-ui';
import { REPEAT_LABELS } from '@/constants/repeat-types';
import {
  asrPlaceholder,
  generateReminder,
  listReminders,
  DEFAULT_USER_PROFILE,
} from '@/lib/api';
import type { ReminderItem, UserProfile } from '@/lib/api';
import { maybeAutoCreateReminderRecord } from '@/lib/reminder_flow';
import {
  requestNotificationPermission,
  scheduleReminderNotification,
  type ReminderForNotification,
} from '@/lib/notification_service';

/** Recording status shown to the user (idle, recording, or stopped with result). */
type RecordingStatusMessage = 'idle' | 'recording' | 'stopped';

/** Scene shortcut: value, label for button, example to prefill input. */
const SCENE_SHORTCUTS = [
  { value: 'medicine' as const, label: '用药', example: '早上7点吃高血压药' },
  { value: 'diet' as const, label: '饮食', example: '早上7点吃早餐' },
  { value: 'exercise' as const, label: '运动', example: '早上8点散步' },
  { value: 'sleep' as const, label: '睡眠', example: '晚上10点睡觉' },
  { value: 'hospital' as const, label: '就医', example: '明天上午9点去医院复诊' },
  { value: 'safety' as const, label: '安全', example: '出门记得带钥匙' },
  { value: 'social' as const, label: '社交', example: '周六上午10点去公园' },
  { value: 'entertainment' as const, label: '娱乐', example: '晚上8点看新闻' },
];

/**
 * A minimal default profile for elder-side auto creation.
 * Used when we don't have a complete user profile in local state.
 */
const DEFAULT_ELDER_PROFILE: UserProfile = {
  name: '老人用户',
  age: 70,
  gender: 'unknown',
  health_conditions: [],
  habits: [],
};

/**
 * Make sure we always have a safe, complete user profile object.
 *
 * Rules:
 * - If a profile exists in local state, use it first.
 * - If some fields are missing/invalid, fill them with defaults.
 */
function buildSafeElderProfile(profile: UserProfile | null | undefined): UserProfile {
  const p = profile ?? DEFAULT_ELDER_PROFILE;
  return {
    name: (p.name ?? '').trim() || DEFAULT_ELDER_PROFILE.name,
    age: Number.isFinite(p.age) ? p.age : DEFAULT_ELDER_PROFILE.age,
    gender: (p.gender ?? '').trim() || DEFAULT_ELDER_PROFILE.gender,
    health_conditions: Array.isArray(p.health_conditions) ? p.health_conditions : [],
    habits: Array.isArray(p.habits) ? p.habits : [],
  };
}

export default function ElderScreen() {
  const [userRequest, setUserRequest] = useState('');
  const [selectedScene, setSelectedScene] = useState<string | null>(null);
  const [reminderText, setReminderText] = useState('');
  const [healthTip, setHealthTip] = useState('');
  const [generationSource, setGenerationSource] = useState<string>('');
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /**
   * A large, clear status message for elderly users.
   * This is different from `error`:
   * - error: something went wrong and user should retry
   * - statusMessage: a friendly success / info message
   */
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [statusKind, setStatusKind] = useState<'success' | 'info' | 'warning' | null>(null);
  // Time parsing result from backend (for display only).
  const [detectedTimeText, setDetectedTimeText] = useState<string>('');
  const [detectedTime24h, setDetectedTime24h] = useState<string>('');
  const [hasDetectedTime, setHasDetectedTime] = useState(false);
  const [latestReminder, setLatestReminder] = useState<ReminderItem | null>(null);
  const [loadingLatest, setLoadingLatest] = useState(false);
  // Store the last scheduled local notification id (if any).
  // This is useful for debugging and for showing a "success" hint to the user.
  const [lastNotificationId, setLastNotificationId] = useState<string | null>(null);
  /**
   * Option: auto-create scheduled reminder when backend detects a clear time.
   * Default: enabled (true) to match expected behavior for elderly users.
   */
  const [autoCreateEnabled, setAutoCreateEnabled] = useState(true);
  /**
   * Generation strategy switch:
   * - false (default): local optimized model first
   * - true: LLM first
   */
  const [preferLlmFirst, setPreferLlmFirst] = useState(false);

  /**
   * Elder profile stored in local state.
   * For now we don't expose a UI editor on the elder page, but keeping it as state
   * makes the auto-create flow robust and easy to extend later.
   */
  const [elderProfile] = useState<UserProfile>(DEFAULT_USER_PROFILE ?? DEFAULT_ELDER_PROFILE);

  // --- Voice recording + ASR (speech recognition) ---
  const [isRecording, setIsRecording] = useState(false);
  const [recordingStatus, setRecordingStatus] = useState<RecordingStatusMessage>('idle');
  /** After stop, local audio file URI. Uploaded to backend ASR to get text. */
  const [recordingUri, setRecordingUri] = useState<string | null>(null);
  const [asrLoading, setAsrLoading] = useState(false);

  // Audio recorder and player from expo-audio.
  // - audioRecorder: used to start/stop recording and get file URI.
  // - player: used to play back the generated reminder audio URL.
  const audioRecorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);
  const player = useAudioPlayer(audioUrl || undefined);

  /** Start recording. Asks for permission first, then starts and updates status. */
  const handleStartRecording = useCallback(async () => {
    if (isRecording) return;
    try {
      // Request microphone permission (expo-audio).
      const { granted } = await AudioModule.requestRecordingPermissionsAsync();
      if (!granted) {
        Alert.alert('需要麦克风权限', '请在设置中允许使用麦克风进行语音输入。');
        return;
      }

      setRecordingStatus('recording');
      setIsRecording(true);
      setRecordingUri(null);
      setError(null);

      // Prepare and start recording with expo-audio.
      await audioRecorder.prepareToRecordAsync();
      await audioRecorder.record();
    } catch (e) {
      setIsRecording(false);
      setRecordingStatus('idle');
      const msg = e instanceof Error ? e.message : '无法开始录音';
      setError(msg);
      Alert.alert('录音失败', msg);
    }
  }, [isRecording, audioRecorder]);

  /**
   * Stop recording, get the file URI, then upload to backend ASR and
   * fill the text input with the recognized text.
   * Text input stays editable so the user can correct or add to the recognized text.
   */
  const handleStopRecording = useCallback(async () => {
    if (!isRecording) return;
    try {
      // Stop recording and get the local file URI from expo-audio.
      await audioRecorder.stop();
      // In expo-audio, the recorded file URI is exposed as `audioRecorder.uri`.
      const uri = audioRecorder.uri ?? null;

      setIsRecording(false);
      setRecordingStatus('stopped');
      setRecordingUri(uri);

      if (!uri) return;

      // Upload to backend ASR and fill the input with recognized text.
      // This may try /asr first and then /asr_placeholder as a fallback.
      setAsrLoading(true);
      setError(null);
      try {
        const recognizedText = await asrPlaceholder(uri);
        setUserRequest(recognizedText);
      } catch (e) {
        const msg = e instanceof Error ? e.message : '语音识别失败';
        setError(msg);
        Alert.alert('识别失败', msg);
      } finally {
        setAsrLoading(false);
      }
    } catch (e) {
      setIsRecording(false);
      setRecordingStatus('idle');
      const msg = e instanceof Error ? e.message : '停止录音失败';
      setError(msg);
      Alert.alert('错误', msg);
    }
  }, [isRecording, audioRecorder]);

  const handleScenePress = useCallback((value: string, example: string) => {
    setSelectedScene(value);
    setUserRequest(example);
    setError(null);
  }, []);

  const handleGenerate = useCallback(async () => {
    const trimmed = userRequest.trim();
    if (!trimmed) {
      setError('请输入提醒内容');
      setStatusMessage(null);
      setStatusKind(null);
      return;
    }
    setLoading(true);
    setError(null);
    setStatusMessage(null);
    setStatusKind(null);
    setDetectedTimeText('');
    setDetectedTime24h('');
    setHasDetectedTime(false);
    setPlaying(false);
    setReminderText('');
    setHealthTip('');
    setGenerationSource('');
    setAudioUrl(null);
    const scene = selectedScene || 'medicine';
    try {
      // 1) Call backend to generate reminder text + TTS audio.
      //    Backend will also return structured time parsing fields like:
      //    - has_time
      //    - parsed_time_24h ("07:00")
      //    - can_auto_create_reminder
      const data = await generateReminder({
        user_request: trimmed,
        scene,
        reminder_time: '早上7点',
        repeat_type: 'once',
        user_profile: buildSafeElderProfile(elderProfile),
        prefer_llm_first: preferLlmFirst,
      });
      setReminderText(data.reminder_text);
      setHealthTip(data.health_tip ?? '');
      setGenerationSource(data.generation_source ?? 'fallback_rule');
      setAudioUrl(data.audio_url || null);
      // Show detected time info (if backend parsed a clear time).
      setHasDetectedTime(Boolean(data.has_time) && Boolean((data.parsed_time_24h ?? '').trim()));
      setDetectedTimeText((data.parsed_time_text ?? '').trim());
      setDetectedTime24h((data.parsed_time_24h ?? '').trim());

      // 2) Elder page flow:
      //    - Always generate reminder text.
      //    - Only auto-create scheduled reminder when the user enables the switch.
      if (!autoCreateEnabled) {
        setStatusKind('info');
        setStatusMessage('已生成提醒内容（已关闭自动创建定时提醒）。');
      } else {
        // The actual "create reminder record" details are shared in `lib/reminder_flow.ts`,
        // so we don't duplicate that logic here.
        try {
          const safeProfile = buildSafeElderProfile(elderProfile);
          const saved = await maybeAutoCreateReminderRecord({
            gen: data,
            scene,
            user_request: trimmed,
            user_profile: safeProfile,
            source_side: 'elder',
            // Default repeat: once (backend may override via suggested_repeat_type)
            defaultRepeatType: 'once',
          });
          if (!saved) {
            // Generated text is ready, but no clear time → do NOT create schedule.
            setStatusKind('info');
            setStatusMessage('已生成提醒内容，但未检测到明确时间，暂未创建定时提醒。');
          } else {
            // Auto-create succeeded.
            setLatestReminder(saved);

            // 3) After successfully creating the reminder record, schedule a local notification
            // using the SAME notification service used by the family page.
            const granted = await requestNotificationPermission();
            if (!granted) {
              setStatusKind('warning');
              setStatusMessage(
                '已根据您提供的时间自动创建提醒，但未授予通知权限，本地提醒可能不会弹出系统通知。'
              );
            } else {
              const reminderForNotification: ReminderForNotification = {
                id: saved.id,
                reminder_time: saved.reminder_time,
                repeat_type: saved.repeat_type,
                created_at: saved.created_at,
                reminder_text: saved.reminder_text,
              };
              const notificationId = await scheduleReminderNotification(reminderForNotification);
              if (notificationId) {
                setLastNotificationId(notificationId);
                setStatusKind('success');
                setStatusMessage('已根据您提供的时间自动创建提醒，并将在设定时间提醒您。');
              } else {
                setStatusKind('warning');
                setStatusMessage('已根据您提供的时间自动创建提醒，但本地通知设置失败。请稍后重试。');
              }
            }
          }
        } catch (e) {
          // Still keep generated reminder text even if saving fails.
          console.warn('[Elder] Auto-create reminder failed:', e);
          setStatusKind('warning');
          setStatusMessage('提醒内容已生成，但定时提醒创建失败，请稍后重试。');
        }
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : '生成提醒失败';
      setError(msg);
      setStatusMessage(null);
      setStatusKind(null);
      Alert.alert('错误', msg);
    } finally {
      setLoading(false);
    }
  }, [userRequest, selectedScene, autoCreateEnabled, elderProfile, preferLlmFirst]);

  const handlePlay = useCallback(async () => {
    if (!audioUrl) {
      Alert.alert('提示', '请先生成提醒');
      return;
    }
    setPlaying(true);
    try {
      // Seek to start so we can replay from the beginning each time.
      await player.seekTo(0);
      await player.play();
    } catch (e) {
      setPlaying(false);
      Alert.alert('错误', e instanceof Error ? e.message : '播放失败');
    } finally {
      setPlaying(false);
    }
  }, [audioUrl, player]);

  const handleViewLatest = useCallback(async () => {
    setLoadingLatest(true);
    setError(null);
    try {
      const list = await listReminders();
      if (list.length > 0) {
        setLatestReminder(list[0]);
      } else {
        setLatestReminder(null);
        Alert.alert('提示', '暂无提醒记录');
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : '获取失败';
      setError(msg);
      Alert.alert('错误', msg);
    } finally {
      setLoadingLatest(false);
    }
  }, []);

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      keyboardShouldPersistTaps="handled">
      <Text style={styles.title}>我的提醒</Text>

      <Text style={styles.label}>选择场景（点击填入示例）</Text>
      <View style={styles.sceneRow}>
        {SCENE_SHORTCUTS.map((s) => {
          const isSelected = selectedScene === s.value;
          return (
            <Pressable
              key={s.value}
              style={({ pressed }) => [
                styles.sceneButton,
                isSelected && styles.sceneButtonSelected,
                pressed && styles.pressed,
              ]}
              onPress={() => handleScenePress(s.value, s.example)}>
              <Text
                style={[
                  styles.sceneButtonText,
                  isSelected && styles.sceneButtonTextSelected,
                ]}
                numberOfLines={1}>
                {s.label}
              </Text>
            </Pressable>
          );
        })}
      </View>

      <Text style={styles.label}>输入提醒内容</Text>
      <TextInput
        style={styles.input}
        value={userRequest}
        onChangeText={(t) => { setUserRequest(t); setError(null); }}
        placeholder="例如：早上7点吃高血压药"
        placeholderTextColor="#999"
        multiline
        editable={!loading}
      />

      {/* Simple switch option for elderly users */}
      <View style={styles.switchRow}>
        <Text style={styles.switchLabel}>检测到时间时自动创建定时提醒</Text>
        <Switch
          value={autoCreateEnabled}
          onValueChange={(v) => {
            setAutoCreateEnabled(v);
            // Clear previous status to avoid confusion.
            setStatusMessage(null);
            setStatusKind(null);
          }}
        />
      </View>

      {/* Generation source switch: default local optimized model first. */}
      <View style={styles.switchRow}>
        <Text style={styles.switchLabel}>LLM优先生成（默认关闭，当前优先本地模型）</Text>
        <Switch
          value={preferLlmFirst}
          onValueChange={(v) => {
            setPreferLlmFirst(v);
            setStatusMessage(null);
            setStatusKind(null);
          }}
        />
      </View>

      {/* --- Voice input: record → upload to ASR placeholder → fill text input --- */}
      <Text style={styles.label}>语音输入</Text>
      <View style={styles.voiceStatusBox}>
        <Text style={styles.voiceStatusText}>
          {recordingStatus === 'idle' &&
            '点击「开始录音」后说话，停止后会将录音上传并识别，自动填入上方输入框'}
          {recordingStatus === 'recording' && '🔴 正在录音...'}
          {recordingStatus === 'stopped' && asrLoading && '⏳ 正在上传并识别语音...'}
          {recordingStatus === 'stopped' && !asrLoading && recordingUri && !error && '✅ 识别成功，已填入输入框'}
          {recordingStatus === 'stopped' && !asrLoading && error && '❌ 识别失败，请重试或手动输入'}
        </Text>
      </View>
      <Pressable
        style={({ pressed }) => [
          styles.bigButton,
          styles.voiceStartButton,
          isRecording && styles.buttonDisabled,
          pressed && styles.pressed,
        ]}
        onPress={handleStartRecording}
        disabled={isRecording}>
        <Text style={styles.buttonText}>开始录音</Text>
      </Pressable>
      <Pressable
        style={({ pressed }) => [
          styles.bigButton,
          styles.voiceStopButton,
          !isRecording && styles.buttonDisabled,
          pressed && styles.pressed,
        ]}
        onPress={handleStopRecording}
        disabled={!isRecording}>
        <Text style={styles.buttonText}>停止录音</Text>
      </Pressable>
      {recordingUri && !asrLoading ? (
        <Text style={styles.hint} numberOfLines={2}>
          录音文件：{Platform.OS === 'web' ? recordingUri : recordingUri.slice(0, 60) + '...'}
        </Text>
      ) : null}

      <Pressable
        style={({ pressed }) => [styles.bigButton, styles.primaryButton, pressed && styles.pressed]}
        onPress={handleGenerate}
        disabled={loading}>
        {loading ? (
          <ActivityIndicator color="#fff" size="small" />
        ) : (
          <Text style={styles.buttonText}>生成提醒</Text>
        )}
      </Pressable>

      {/* Detected time display (large & clear) */}
      {hasDetectedTime ? (
        <View style={styles.detectedTimeBox}>
          <Text style={styles.detectedTimeText}>
            检测到提醒时间：{detectedTimeText} {detectedTime24h}
          </Text>
          {autoCreateEnabled ? (
            <Text style={styles.detectedTimeSubText}>系统将自动为您创建定时提醒</Text>
          ) : null}
        </View>
      ) : null}

      {/* Large, clear status message for elderly users */}
      {statusMessage ? (
        <View
          style={[
            styles.statusBox,
            statusKind === 'success' && styles.statusBoxSuccess,
            statusKind === 'warning' && styles.statusBoxWarning,
          ]}>
          <Text style={styles.statusText}>{statusMessage}</Text>
        </View>
      ) : null}

      {error ? (
        <View style={styles.errorBox}>
          <Text style={styles.errorText}>{error}</Text>
        </View>
      ) : null}

      {reminderText ? (
        <View style={styles.resultBox}>
          <Text style={styles.resultLabel}>提醒内容</Text>
          <Text style={styles.resultText}>{reminderText}</Text>
          {healthTip ? (
            <>
              <Text style={styles.resultLabel}>健康提示</Text>
              <Text style={styles.resultText}>{healthTip}</Text>
            </>
          ) : null}
          <Text style={styles.generationSource}>
            {generationSource === 'llm'
              ? '生成来源：LLM'
              : generationSource === 'local_model'
                ? '生成来源：本地优化模型'
                : '生成来源：规则回退'}
          </Text>
        </View>
      ) : null}

      <Pressable
        style={({ pressed }) => [
          styles.bigButton,
          styles.secondaryButton,
          (!audioUrl || playing) && styles.buttonDisabled,
          pressed && styles.pressed,
        ]}
        onPress={handlePlay}
        disabled={!audioUrl || playing}>
        <Text style={styles.buttonText}>
          {playing ? '播放中...' : '🔊 播放语音'}
        </Text>
      </Pressable>

      <Pressable
        style={({ pressed }) => [styles.bigButton, styles.outlineButton, pressed && styles.pressed]}
        onPress={handleViewLatest}
        disabled={loadingLatest}>
        {loadingLatest ? (
          <ActivityIndicator color="#333" size="small" />
        ) : (
          <Text style={styles.outlineButtonText}>查看最新提醒</Text>
        )}
      </Pressable>

      {latestReminder ? (
        <View style={styles.resultBox}>
          <Text style={styles.resultLabel}>最新一条</Text>
          <Text style={styles.resultText}>{latestReminder.reminder_text}</Text>
          <Text style={styles.hint}>
            {latestReminder.reminder_time} · 重复：{REPEAT_LABELS[latestReminder.repeat_type] ?? latestReminder.repeat_type}
          </Text>
          {lastNotificationId ? (
            <Text style={styles.hint}>本地通知ID：{lastNotificationId}</Text>
          ) : null}
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  content: { padding: ElderlyUI.sectionGap, paddingBottom: 48 },
  title: {
    fontSize: ElderlyUI.titleFontSize,
    fontWeight: 'bold',
    color: '#333',
    marginBottom: ElderlyUI.sectionGap,
    textAlign: 'center',
  },
  label: {
    fontSize: ElderlyUI.labelFontSize,
    color: '#555',
    marginBottom: 10,
  },
  sceneRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 10,
    marginBottom: ElderlyUI.sectionGap,
  },
  sceneButton: {
    minHeight: ElderlyUI.touchTargetMin,
    minWidth: 72,
    paddingHorizontal: 16,
    paddingVertical: 12,
    borderRadius: 12,
    backgroundColor: '#e5e7eb',
    justifyContent: 'center',
    alignItems: 'center',
  },
  sceneButtonSelected: {
    backgroundColor: '#2563eb',
  },
  sceneButtonText: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#374151',
    fontWeight: '600',
  },
  sceneButtonTextSelected: {
    color: '#fff',
  },
  input: {
    fontSize: ElderlyUI.bodyFontSize,
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: ElderlyUI.inputPadding,
    minHeight: 120,
    marginBottom: ElderlyUI.sectionGap,
    borderWidth: 1,
    borderColor: '#ddd',
  },
  bigButton: {
    minHeight: ElderlyUI.buttonMinHeight,
    borderRadius: 12,
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: 16,
  },
  voiceStatusBox: {
    backgroundColor: '#f0f9ff',
    borderRadius: 12,
    padding: ElderlyUI.inputPadding,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: '#bae6fd',
  },
  voiceStatusText: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#0c4a6e',
    textAlign: 'center',
  },
  voiceStartButton: { backgroundColor: '#0ea5e9' },
  voiceStopButton: { backgroundColor: '#dc2626' },
  primaryButton: { backgroundColor: '#2563eb' },
  secondaryButton: { backgroundColor: '#16a34a' },
  outlineButton: {
    backgroundColor: 'transparent',
    borderWidth: 2,
    borderColor: '#333',
  },
  buttonDisabled: { opacity: 0.6 },
  pressed: { opacity: 0.85 },
  buttonText: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#fff',
    fontWeight: '600',
  },
  outlineButtonText: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#333',
    fontWeight: '600',
  },
  resultBox: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: ElderlyUI.inputPadding,
    marginBottom: ElderlyUI.sectionGap,
    borderWidth: 1,
    borderColor: '#e5e7eb',
  },
  resultLabel: {
    fontSize: ElderlyUI.labelFontSize,
    color: '#666',
    marginBottom: 8,
  },
  resultText: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#1f2937',
    lineHeight: 36,
  },
  generationSource: {
    fontSize: ElderlyUI.hintFontSize,
    color: '#6b7280',
    marginTop: 12,
    fontStyle: 'italic',
  },
  hint: {
    fontSize: ElderlyUI.hintFontSize,
    color: '#888',
    marginTop: 8,
  },
  errorBox: {
    backgroundColor: '#fef2f2',
    borderRadius: 12,
    padding: 16,
    marginBottom: 16,
    borderWidth: 1,
    borderColor: '#fecaca',
  },
  errorText: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#dc2626',
  },
  statusBox: {
    backgroundColor: '#eff6ff',
    borderRadius: 12,
    padding: 16,
    marginBottom: 16,
    borderWidth: 1,
    borderColor: '#bfdbfe',
  },
  statusBoxSuccess: {
    backgroundColor: '#f0fdf4',
    borderColor: '#bbf7d0',
  },
  statusBoxWarning: {
    backgroundColor: '#fffbeb',
    borderColor: '#fde68a',
  },
  statusText: {
    fontSize: ElderlyUI.labelFontSize, // large & readable
    color: '#111827',
    lineHeight: 30,
    fontWeight: '700',
    textAlign: 'center',
  },
  detectedTimeBox: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: ElderlyUI.inputPadding,
    marginBottom: 16,
    borderWidth: 2,
    borderColor: '#2563eb',
  },
  detectedTimeText: {
    fontSize: ElderlyUI.labelFontSize,
    color: '#111827',
    fontWeight: '800',
    lineHeight: 32,
    textAlign: 'center',
  },
  detectedTimeSubText: {
    marginTop: 8,
    fontSize: ElderlyUI.bodyFontSize,
    color: '#2563eb',
    fontWeight: '700',
    textAlign: 'center',
  },
  switchRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: ElderlyUI.inputPadding,
    marginBottom: ElderlyUI.sectionGap,
    borderWidth: 1,
    borderColor: '#e5e7eb',
  },
  switchLabel: {
    flex: 1,
    paddingRight: 12,
    fontSize: ElderlyUI.labelFontSize,
    color: '#111827',
    fontWeight: '700',
    lineHeight: 28,
  },
});
