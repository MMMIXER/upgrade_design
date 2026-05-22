/**
 * Family tab: form to create a reminder for an elder.
 * Submits to POST /reminders. Simple, large-font UI.
 *
 * 注意：为兼容 Expo Go，本页面暂不直接使用 expo-notifications。
 * 通知相关的通用封装已放在 `lib/notification_service.ts` 中，
 * 如需在 Dev Client 或正式包中启用，可在对应环境下导入并调用。
 */

import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { ElderlyUI } from '@/constants/elderly-ui';
import { REPEAT_HELPER_TEXT, REPEAT_LABELS, REPEAT_VALUES } from '@/constants/repeat-types';
import {
  createReminder,
  deleteReminder,
  generateReminder,
  listReminders,
  DEFAULT_USER_PROFILE,
} from '@/lib/api';
import { maybeAutoCreateReminderRecord } from '@/lib/reminder_flow';
import { getNextTriggerTime, getTimeDiffText } from '@/lib/schedule';
import type { ReminderItem, UserProfile } from '@/lib/api';
import {
  requestNotificationPermission,
  scheduleReminderNotification,
  cancelReminderNotification,
  type ReminderForNotification,
} from '@/lib/notification_service';

const SCENE_LABELS: Record<string, string> = {
  medicine: '用药',
  diet: '饮食',
  exercise: '运动',
  sleep: '睡眠',
  hospital: '就医',
  safety: '安全',
  social: '社交',
  entertainment: '娱乐',
};

const SOURCE_SIDE_LABELS: Record<string, string> = {
  elder: 'Created by Elder',
  family: 'Created by Family',
};

function formatCreatedAt(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleDateString('zh-CN', {
      month: 'numeric',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export default function FamilyScreen() {
  // Elder profile
  const [elderName, setElderName] = useState(DEFAULT_USER_PROFILE.name);
  const [age, setAge] = useState(String(DEFAULT_USER_PROFILE.age));
  const [gender, setGender] = useState(DEFAULT_USER_PROFILE.gender);
  const [healthConditions, setHealthConditions] = useState('');
  const [habits, setHabits] = useState('');

  // Reminder fields
  const [reminderScene, setReminderScene] = useState('medicine');
  const [reminderTime, setReminderTime] = useState('早上7点');
  const [repeatType, setRepeatType] = useState('daily');
  const [userRequest, setUserRequest] = useState('');

  const [creating, setCreating] = useState(false);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<ReminderItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  // 记录 reminderId -> notificationId，便于删除提醒时取消对应本地通知
  const [notificationIds, setNotificationIds] = useState<Record<string, string>>({});
  // 最近一次创建/编辑的提醒，将会在多久后触发（类似闹钟提示）
  const [timeDiffText, setTimeDiffText] = useState<string | null>(null);
  // 最近一次生成的内容（用于展示 reminder_text, health_tip, generation_source）
  const [lastGenerated, setLastGenerated] = useState<{
    reminder_text: string;
    health_tip: string;
    generation_source: string;
  } | null>(null);

  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    setError(null);
    try {
      const list = await listReminders();
      setHistory(list);
    } catch (e) {
      setError(e instanceof Error ? e.message : '加载失败');
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const handleCreateReminder = useCallback(async () => {
    const trimmedRequest = userRequest.trim();
    if (!trimmedRequest) {
      setError('请填写提醒内容（user request）');
      return;
    }
    const normalizedRepeat = repeatType.trim().toLowerCase();
    if (!REPEAT_VALUES.includes(normalizedRepeat as typeof REPEAT_VALUES[number])) {
      setError('重复类型只能是 once、daily 或 weekly');
      return;
    }

    setCreating(true);
    setError(null);
    setSuccessMessage(null);

    const profile: UserProfile = {
      name: elderName.trim() || DEFAULT_USER_PROFILE.name,
      age: parseInt(age, 10) || 0,
      gender: gender.trim() || '男',
      health_conditions: healthConditions ? healthConditions.split(/[,，]/).map((s) => s.trim()).filter(Boolean) : [],
      habits: habits ? habits.split(/[,，]/).map((s) => s.trim()).filter(Boolean) : [],
    };

    try {
      // 1）先向后端请求生成自然语言提醒文案
      const gen = await generateReminder({
        user_request: trimmedRequest,
        scene: reminderScene,
        reminder_time: reminderTime,
        repeat_type: normalizedRepeat,
        user_profile: profile,
      });

      // 2）在后端保存这条提醒记录（复用共享 helper，避免重复拼装创建逻辑）
      //
      // Family page has an explicit reminderTime input, so we still want to create
      // even if user_request doesn't include a time. To keep the helper simple,
      // we "force" the same create API call here when auto-create conditions are not met.
      //
      // - If backend parsed a clear time: we can use its parsed time (optional).
      // - Otherwise: use the user-entered reminderTime from this form.
      const autoSaved = await maybeAutoCreateReminderRecord({
        gen,
        scene: reminderScene,
        user_request: trimmedRequest,
        user_profile: profile,
        source_side: 'family',
        target_user_type: 'elderly',
        defaultRepeatType: (normalizedRepeat as any) ?? 'once',
      });
      const saved = autoSaved
        ? autoSaved
        : await createReminder({
            source_side: 'family',
            scene: reminderScene,
            user_request: trimmedRequest,
            reminder_text: gen.reminder_text,
            reminder_time: reminderTime,
            repeat_type: normalizedRepeat,
            user_profile: profile,
            target_user_type: 'elderly',
          });

      // 3）在当前设备上调度一条“本地通知”
      console.log('[Family] Start create reminder & schedule local notification');

      const granted = await requestNotificationPermission();
      if (!granted) {
        console.warn('用户未授予通知权限，本地提醒不会弹出系统通知。');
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
          setNotificationIds((prev) => ({ ...prev, [saved.id]: notificationId }));
        }
        console.log('[Family] scheduleReminderNotification id:', notificationId);
      }

      // 基于后端返回的 created_at、repeat_type 和 reminder_time 计算“多久后提醒”的前端提示
      const diffText = getTimeDiffText(saved.reminder_time, saved.repeat_type, saved.created_at);
      setTimeDiffText(diffText);

      // 保存最近生成的内容，用于展示 reminder_text, health_tip, generation_source
      setLastGenerated({
        reminder_text: gen.reminder_text,
        health_tip: gen.health_tip ?? '',
        generation_source: gen.generation_source ?? 'fallback_rule',
      });

      setSuccessMessage(diffText ? `已创建成功，${diffText}` : '已创建成功！');
      setUserRequest('');
      loadHistory();
      Alert.alert('成功', '已为长辈创建提醒');
    } catch (e) {
      const msg = e instanceof Error ? e.message : '创建失败';
      setError(msg);
      Alert.alert('错误', msg);
    } finally {
      setCreating(false);
    }
  }, [
    elderName,
    age,
    gender,
    healthConditions,
    habits,
    reminderScene,
    reminderTime,
    repeatType,
    userRequest,
    loadHistory,
  ]);

  const handleDelete = useCallback(
    async (id: string) => {
      setDeletingId(id);
      setError(null);
      try {
        await deleteReminder(id);
        // 删除后端数据的同时，若有对应本地通知也一并取消
        const notificationId = notificationIds[id];
        if (notificationId) {
          await cancelReminderNotification(notificationId);
          setNotificationIds((prev) => {
            const copy = { ...prev };
            delete copy[id];
            return copy;
          });
        }
        await loadHistory();
      } catch (e) {
        const msg = e instanceof Error ? e.message : '删除失败';
        setError(msg);
        Alert.alert('错误', msg);
      } finally {
        setDeletingId(null);
      }
    },
    [loadHistory, notificationIds]
  );

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      keyboardShouldPersistTaps="handled">
      <Text style={styles.title}>为长辈创建提醒</Text>

      {/* Elder profile */}
      <Text style={styles.sectionTitle}>长辈信息</Text>
      <View style={styles.row}>
        <Text style={styles.label}>长辈姓名</Text>
        <TextInput
          style={styles.input}
          value={elderName}
          onChangeText={(t) => { setElderName(t); setError(null); }}
          placeholder="如：张爷爷"
          placeholderTextColor="#999"
        />
      </View>
      <View style={styles.row}>
        <Text style={styles.label}>年龄</Text>
        <TextInput
          style={styles.input}
          value={age}
          onChangeText={(t) => { setAge(t); setError(null); }}
          placeholder="如：70"
          placeholderTextColor="#999"
          keyboardType="number-pad"
        />
      </View>
      <View style={styles.row}>
        <Text style={styles.label}>性别</Text>
        <TextInput
          style={styles.input}
          value={gender}
          onChangeText={(t) => { setGender(t); setError(null); }}
          placeholder="男 / 女"
          placeholderTextColor="#999"
        />
      </View>
      <View style={styles.row}>
        <Text style={styles.label}>健康状况（选填，逗号分隔）</Text>
        <TextInput
          style={styles.input}
          value={healthConditions}
          onChangeText={(t) => { setHealthConditions(t); setError(null); }}
          placeholder="如：高血压，糖尿病"
          placeholderTextColor="#999"
        />
      </View>
      <View style={styles.row}>
        <Text style={styles.label}>习惯（选填，逗号分隔）</Text>
        <TextInput
          style={styles.input}
          value={habits}
          onChangeText={(t) => { setHabits(t); setError(null); }}
          placeholder="如：早起，午睡"
          placeholderTextColor="#999"
        />
      </View>

      {/* Reminder settings */}
      <Text style={styles.sectionTitle}>提醒设置</Text>
      <View style={styles.row}>
        <Text style={styles.label}>提醒场景</Text>
        <TextInput
          style={styles.input}
          value={reminderScene}
          onChangeText={(t) => { setReminderScene(t); setError(null); }}
          placeholder="用药/饮食/运动/睡眠/就医/安全/社交/娱乐"
          placeholderTextColor="#999"
        />
      </View>
      <View style={styles.row}>
        <Text style={styles.label}>提醒时间</Text>
        <TextInput
          style={styles.input}
          value={reminderTime}
          onChangeText={(t) => {
            setReminderTime(t);
            setError(null);
            // 清空前端预估提示，等待真正创建成功后再用后端返回的 created_at 计算更准确的时间差
            setTimeDiffText(null);
          }}
          placeholder="如：早上7点 或 12:40"
          placeholderTextColor="#999"
        />
        {timeDiffText ? (
          <Text style={styles.helperText}>{timeDiffText}</Text>
        ) : null}
      </View>
      <View style={styles.row}>
        <Text style={styles.label}>重复类型</Text>
        <TextInput
          style={styles.input}
          value={repeatType}
          onChangeText={(t) => { setRepeatType(t); setError(null); }}
          placeholder="once / daily / weekly（一次 / 每天 / 每周）"
          placeholderTextColor="#999"
        />
        <Text style={styles.helperText}>{REPEAT_HELPER_TEXT}</Text>
      </View>
      <View style={styles.row}>
        <Text style={styles.label}>提醒内容（user request）</Text>
        <TextInput
          style={[styles.input, styles.inputMultiline]}
          value={userRequest}
          onChangeText={(t) => { setUserRequest(t); setError(null); }}
          placeholder="如：早上7点吃高血压药"
          placeholderTextColor="#999"
          multiline
        />
      </View>

      {error ? (
        <View style={styles.errorBox}>
          <Text style={styles.errorText}>{error}</Text>
        </View>
      ) : null}
      {successMessage ? (
        <View style={styles.successBox}>
          <Text style={styles.successText}>{successMessage}</Text>
        </View>
      ) : null}

      <Pressable
        style={({ pressed }) => [styles.submitButton, pressed && styles.pressed]}
        onPress={handleCreateReminder}
        disabled={creating}>
        {creating ? (
          <ActivityIndicator color="#fff" size="small" />
        ) : (
          <Text style={styles.submitButtonText}>Create Reminder</Text>
        )}
      </Pressable>

      {lastGenerated ? (
        <View style={styles.lastGeneratedBox}>
          <Text style={styles.sectionTitle}>最近生成内容</Text>
          <View style={styles.historyCard}>
            <View style={styles.historyRow}>
              <Text style={styles.historyLabel}>提醒内容</Text>
              <Text style={styles.historyValue}>{lastGenerated.reminder_text}</Text>
            </View>
            {lastGenerated.health_tip ? (
              <View style={styles.historyRow}>
                <Text style={styles.historyLabel}>健康提示</Text>
                <Text style={styles.historyValue}>{lastGenerated.health_tip}</Text>
              </View>
            ) : null}
            <Text style={styles.generationSource}>
              {lastGenerated.generation_source === 'llm' ? 'LLM generated' : 'Fallback template generated'}
            </Text>
          </View>
        </View>
      ) : null}

      <Text style={styles.sectionTitle}>提醒记录</Text>
      <Pressable
        style={({ pressed }) => [styles.refreshButton, pressed && styles.pressed]}
        onPress={loadHistory}
        disabled={loadingHistory}>
        <Text style={styles.refreshButtonText}>
          {loadingHistory ? '加载中...' : '刷新列表'}
        </Text>
      </Pressable>
      {history.length === 0 && !loadingHistory ? (
        <Text style={styles.hint}>暂无记录</Text>
      ) : (
        history.map((item) => {
          const elderNameDisplay = item.user_profile?.name ?? '—';
          const sceneDisplay = SCENE_LABELS[item.scene] ?? item.scene;
          const repeatDisplay = REPEAT_LABELS[item.repeat_type] ?? item.repeat_type;
          const sourceDisplay = SOURCE_SIDE_LABELS[item.source_side ?? 'family'] ?? 'Created by Family';
          const nextTrigger = getNextTriggerTime(item.reminder_time, item.repeat_type, item.created_at);
          const isDeleting = deletingId === item.id;
          return (
            <View key={item.id} style={styles.historyCard}>
              <View style={styles.historyRow}>
                <Text style={styles.historyLabel}>场景</Text>
                <Text style={styles.historyValue}>{sceneDisplay}</Text>
              </View>
              <View style={styles.historyRow}>
                <Text style={styles.historyLabel}>提醒时间</Text>
                <Text style={styles.historyValue}>{item.reminder_time}</Text>
              </View>
              <View style={styles.historyRow}>
                <Text style={styles.historyLabel}>重复类型</Text>
                <Text style={styles.historyValue}>{repeatDisplay}（{item.repeat_type}）</Text>
              </View>
              <View style={styles.historyRow}>
                <Text style={styles.historyLabel}>下次触发</Text>
                <Text style={styles.historyValue}>{nextTrigger}</Text>
              </View>
              <View style={styles.historyRow}>
                <Text style={styles.historyLabel}>来源</Text>
                <Text style={styles.historyValue}>{sourceDisplay}</Text>
              </View>
              <View style={styles.historyRow}>
                <Text style={styles.historyLabel}>提醒内容</Text>
                <Text style={styles.historyValue}>{item.reminder_text}</Text>
              </View>
              <View style={styles.historyRow}>
                <Text style={styles.historyLabel}>长辈</Text>
                <Text style={styles.historyValue}>{elderNameDisplay}</Text>
              </View>
              <Pressable
                style={({ pressed }) => [
                  styles.deleteButton,
                  (isDeleting || pressed) && styles.deleteButtonDisabled,
                ]}
                onPress={() => handleDelete(item.id)}
                disabled={isDeleting}>
                {isDeleting ? (
                  <ActivityIndicator color="#fff" size="small" />
                ) : (
                  <Text style={styles.deleteButtonText}>删除</Text>
                )}
              </Pressable>
            </View>
          );
        })
      )}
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
  sectionTitle: {
    fontSize: ElderlyUI.labelFontSize,
    fontWeight: '600',
    color: '#333',
    marginTop: 12,
    marginBottom: 10,
  },
  row: { marginBottom: 14 },
  label: {
    fontSize: ElderlyUI.labelFontSize,
    color: '#555',
    marginBottom: 6,
  },
  input: {
    fontSize: ElderlyUI.bodyFontSize,
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: ElderlyUI.inputPadding,
    borderWidth: 1,
    borderColor: '#ddd',
  },
  helperText: {
    fontSize: ElderlyUI.hintFontSize,
    color: '#6b7280',
    marginTop: 6,
    lineHeight: 24,
  },
  inputMultiline: { minHeight: 88 },
  errorBox: {
    backgroundColor: '#fef2f2',
    borderRadius: 12,
    padding: 14,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: '#fecaca',
  },
  errorText: { fontSize: ElderlyUI.bodyFontSize, color: '#dc2626' },
  successBox: {
    backgroundColor: '#f0fdf4',
    borderRadius: 12,
    padding: 14,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: '#bbf7d0',
  },
  successText: { fontSize: ElderlyUI.bodyFontSize, color: '#166534', fontWeight: '600' },
  submitButton: {
    minHeight: ElderlyUI.buttonMinHeight,
    borderRadius: 12,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: '#2563eb',
    marginTop: 8,
    marginBottom: 20,
  },
  submitButtonText: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#fff',
    fontWeight: '600',
  },
  refreshButton: {
    paddingVertical: 14,
    paddingHorizontal: 20,
    borderRadius: 12,
    backgroundColor: '#e5e7eb',
    alignSelf: 'flex-start',
    marginBottom: 12,
  },
  refreshButtonText: { fontSize: ElderlyUI.bodyFontSize, color: '#374151', fontWeight: '600' },
  pressed: { opacity: 0.85 },
  hint: { fontSize: ElderlyUI.hintFontSize, color: '#888', marginTop: 8 },
  historyCard: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: ElderlyUI.inputPadding,
    marginBottom: 14,
    borderWidth: 1,
    borderColor: '#e5e7eb',
  },
  historyRow: {
    marginBottom: 8,
  },
  historyLabel: {
    fontSize: ElderlyUI.hintFontSize,
    color: '#6b7280',
    marginBottom: 2,
  },
  historyValue: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#1f2937',
    lineHeight: 26,
  },
  deleteButton: {
    marginTop: 10,
    paddingVertical: 12,
    paddingHorizontal: 20,
    borderRadius: 10,
    backgroundColor: '#dc2626',
    alignSelf: 'flex-start',
  },
  deleteButtonDisabled: { opacity: 0.7 },
  deleteButtonText: {
    fontSize: ElderlyUI.bodyFontSize,
    color: '#fff',
    fontWeight: '600',
  },
  lastGeneratedBox: {
    marginBottom: 16,
  },
  generationSource: {
    fontSize: ElderlyUI.hintFontSize,
    color: '#6b7280',
    marginTop: 8,
    fontStyle: 'italic',
  },
});
