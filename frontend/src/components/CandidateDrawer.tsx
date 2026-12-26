import React, { useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Divider,
  Drawer,
  Form,
  Input,
  List,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Tag,
  Timeline,
  Typography,
  message,
} from 'antd';
import {
  CalendarOutlined,
  CheckCircleFilled,
  CloseCircleOutlined,
  ExclamationCircleFilled,
  EyeOutlined,
  HistoryOutlined,
  LockOutlined,
  SaveOutlined,
  UserSwitchOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { api } from '../api/client';
import type { CandidateDetail, StationItem, StationRecommendationItem } from '../types/api';

const { Text, Paragraph } = Typography;

export const STATUS_META: Record<string, { label: string; color: string }> = {
  new: { label: '新线索', color: 'default' },
  collecting: { label: 'AI 收集中', color: 'processing' },
  complete: { label: '建档完成', color: 'cyan' },
  booked: { label: '已预约面试', color: 'blue' },
  interviewed: { label: '已到站面试', color: 'purple' },
  hired: { label: '已确认录用', color: 'success' },
  rejected: { label: '已标记不合适', color: 'error' },
  handoff: { label: '待人工跟进', color: 'warning' },
};

interface CandidateDrawerProps {
  candidateId: string | null;
  stations: StationItem[];
  onClose: () => void;
  onUpdated: () => void;
}

export const CandidateDrawer: React.FC<CandidateDrawerProps> = ({
  candidateId,
  stations,
  onClose,
  onUpdated,
}) => {
  const [detail, setDetail] = useState<CandidateDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm();

  // Strictly transient one-time revealed phone state (NEVER cached in storage or list!)
  const [revealedPhone, setRevealedPhone] = useState<{ plain: string; auditId: string; secondsLeft: number } | null>(
    null,
  );
  const timerRef = useRef<number | null>(null);

  // Reveal phone modal
  const [revealModalOpen, setRevealModalOpen] = useState(false);
  const [revealReason, setRevealReason] = useState('');
  const [revealLoading, setRevealLoading] = useState(false);

  // Reject modal (mandatory reason!)
  const [rejectModalOpen, setRejectModalOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [rejectLoading, setRejectLoading] = useState(false);

  // Handoff modal
  const [handoffModalOpen, setHandoffModalOpen] = useState(false);
  const [handoffReason, setHandoffReason] = useState('');

  // Book interview modal with Haversine recommendation
  const [bookModalOpen, setBookModalOpen] = useState(false);
  const [recommended, setRecommended] = useState<StationRecommendationItem[]>([]);
  const [selectedStationId, setSelectedStationId] = useState<string>('');
  const [selectedSlotStart, setSelectedSlotStart] = useState<string>('');
  const [bookNotes, setBookNotes] = useState('');
  const [bookLoading, setBookLoading] = useState(false);

  const clearRevealedPhone = () => {
    if (timerRef.current) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    setRevealedPhone(null);
  };

  const fetchDetail = async (id: string) => {
    setLoading(true);
    try {
      const data = await api.getCandidateDetail(id);
      setDetail(data);
      form.setFieldsValue({
        birth_ym: data.birth_ym || undefined,
        area_text: data.area_text || '',
        job_type: data.job_type,
        has_ebike: data.has_ebike === true,
        start_text: data.start_text || '',
        experience_text: data.experience_text || '',
        health_cert: data.health_cert,
        station_id: data.station_id || undefined,
        edit_reason: '招聘专员核实修正',
      });
    } catch (err) {
      message.error(err instanceof Error ? err.message : '加载候选人详情失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    clearRevealedPhone();
    if (candidateId) {
      fetchDetail(candidateId);
    } else {
      setDetail(null);
    }
    return () => clearRevealedPhone();
  }, [candidateId]);

  const handleSaveFields = async () => {
    if (!detail) return;
    setSaving(true);
    try {
      const vals = await form.validateFields();
      const updated = await api.updateCandidate(detail.id, vals);
      setDetail(updated);
      message.success('AI 建档字段已更新并写入字段级修改留痕');
      onUpdated();
    } catch (err) {
      if (err instanceof Error) message.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleRevealSubmit = async () => {
    if (!detail) return;
    const trimmed = revealReason.trim();
    if (trimmed.length < 2) {
      message.warning('请填写查看完整手机号的具体理由（至少 2 个字）');
      return;
    }
    setRevealLoading(true);
    try {
      const res = await api.revealCandidatePhone(detail.id, trimmed);
      clearRevealedPhone();
      setRevealedPhone({ plain: res.phone_plain, auditId: res.audit_id, secondsLeft: 60 });
      timerRef.current = window.setInterval(() => {
        setRevealedPhone((prev) => {
          if (!prev || prev.secondsLeft <= 1) {
            if (timerRef.current) window.clearInterval(timerRef.current);
            return null;
          }
          return { ...prev, secondsLeft: prev.secondsLeft - 1 };
        });
      }, 1000);
      setRevealModalOpen(false);
      setRevealReason('');
      message.success('已通过保险箱 detokenize 校验并写入审计，明文仅本次临时展示');
    } catch (err) {
      message.error(err instanceof Error ? err.message : '查看明文失败');
    } finally {
      setRevealLoading(false);
    }
  };

  const handleRejectSubmit = async () => {
    if (!detail) return;
    if (!rejectReason.trim()) {
      message.warning('「标记不合适」必须填写理由，无法空理由提交');
      return;
    }
    setRejectLoading(true);
    try {
      await api.transitionCandidate(detail.id, {
        target_status: 'rejected',
        reason: rejectReason.trim(),
      });
      setRejectModalOpen(false);
      setRejectReason('');
      message.success('已标记不合适并记录理由及 Outbox 事件');
      await fetchDetail(detail.id);
      onUpdated();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '状态流转失败');
    } finally {
      setRejectLoading(false);
    }
  };

  const handleTransition = async (target: string, extra: { reason?: string; human_confirmed?: boolean } = {}) => {
    if (!detail) return;
    try {
      await api.transitionCandidate(detail.id, { target_status: target, ...extra });
      message.success(`状态已更新为「${STATUS_META[target]?.label || target}」`);
      await fetchDetail(detail.id);
      onUpdated();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '状态流转失败');
    }
  };

  const openBookModal = async () => {
    if (!detail) return;
    setBookModalOpen(true);
    try {
      const targetDate = dayjs().add(1, 'day').format('YYYY-MM-DD');
      const res = await api.recommendStations(31.2047, 121.6024, targetDate);
      setRecommended(res.items);
      const firstAvail = res.items.find((r) => r.station.open_quota > 0);
      if (firstAvail) {
        setSelectedStationId(firstAvail.station.id);
        const firstSlot = firstAvail.bookable_slots.find((s) => s.available);
        setSelectedSlotStart(firstSlot ? firstSlot.slot_start : '');
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '加载推荐站点失败');
    }
  };

  const handleConfirmBooking = async () => {
    if (!detail || !selectedStationId || !selectedSlotStart) {
      message.warning('请选择站点和可约时段');
      return;
    }
    setBookLoading(true);
    try {
      await api.createBooking({
        candidate_id: detail.id,
        station_id: selectedStationId,
        slot_start: selectedSlotStart,
        notes: bookNotes || '专员工作台确认面试预约',
      });
      setBookModalOpen(false);
      setBookNotes('');
      message.success('面试预约已确认，名额已原子扣减并产生 booking.created 事件');
      await fetchDetail(detail.id);
      onUpdated();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '预约失败');
    } finally {
      setBookLoading(false);
    }
  };

  const allowed = new Set(detail?.allowed_transitions || []);
  const statusInfo = detail ? STATUS_META[detail.status] || { label: detail.status, color: 'default' } : null;
  const activeStationRec = recommended.find((r) => r.station.id === selectedStationId);

  return (
    <>
      <Drawer
        title={
          detail ? (
            <Space>
              <span>候选人档案 · {detail.name_masked}</span>
              {statusInfo && <Tag color={statusInfo.color}>{statusInfo.label}</Tag>}
              <Tag color="geekblue">意向度 {detail.intent_score}</Tag>
            </Space>
          ) : (
            '候选人档案'
          )
        }
        width={760}
        open={Boolean(candidateId)}
        onClose={() => {
          clearRevealedPhone();
          onClose();
        }}
        loading={loading}
      >
        {detail && (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            {/* 1. Masked Phone + One-Time Vault Reveal */}
            <Card size="small" style={{ background: '#f8fafc', borderRadius: 10 }}>
              <Space style={{ justifyContent: 'space-between', width: '100%' }} wrap>
                <Space>
                  <LockOutlined style={{ color: '#2563eb' }} />
                  <Text strong>联系电话（默认掩码）：</Text>
                  <Text code style={{ fontSize: 15 }}>
                    {detail.phone_masked}
                  </Text>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    Token: {detail.phone_token.slice(0, 18)}…
                  </Text>
                </Space>
                <Button
                  size="small"
                  icon={<EyeOutlined />}
                  onClick={() => setRevealModalOpen(true)}
                  data-testid="btn-open-reveal-phone"
                >
                  查看完整手机号
                </Button>
              </Space>

              {revealedPhone && (
                <Alert
                  style={{ marginTop: 12 }}
                  type="warning"
                  showIcon
                  message={
                    <Space>
                      <span>完整手机号（仅本次展示，不在前端缓存）：</span>
                      <Text strong copyable style={{ fontSize: 16 }}>
                        {revealedPhone.plain}
                      </Text>
                      <Tag color="orange">{revealedPhone.secondsLeft}s 后自动隐藏</Tag>
                    </Space>
                  }
                  description={`保险箱审计流水号：${revealedPhone.auditId}（关闭抽屉或倒计时结束后立即从内存销毁）`}
                  action={
                    <Button size="small" onClick={clearRevealedPhone}>
                      立即隐藏
                    </Button>
                  }
                />
              )}
            </Card>

            {/* 2. Human Decision Actions */}
            <Card size="small" title="人工决策与流转操作（录用与淘汰始终由人确认）" style={{ borderRadius: 10 }}>
              <Space wrap>
                {allowed.has('booked') && (
                  <Button type="primary" icon={<CalendarOutlined />} onClick={openBookModal}>
                    确认预约面试
                  </Button>
                )}
                {allowed.has('complete') && detail.status !== 'booked' && (
                  <Button onClick={() => handleTransition('complete')}>标记建档完成</Button>
                )}
                {allowed.has('interviewed') && (
                  <Button type="primary" ghost onClick={() => handleTransition('interviewed')}>
                    标记已到站面试
                  </Button>
                )}
                {allowed.has('handoff') && (
                  <Button
                    icon={<UserSwitchOutlined />}
                    onClick={() => setHandoffModalOpen(true)}
                  >
                    转人工跟进
                  </Button>
                )}
                {allowed.has('hired') && (
                  <Popconfirm
                    title="人工最终确认录用"
                    description="请确认该候选人已完成面试评估并符合上岗条件。录用操作将写入 Outbox 事件。"
                    okText="人工确认录用"
                    cancelText="取消"
                    onConfirm={() => handleTransition('hired', { human_confirmed: true, reason: '专员人工确认录用' })}
                  >
                    <Button type="primary" style={{ background: '#16a34a' }}>
                      确认录用（人工复核）
                    </Button>
                  </Popconfirm>
                )}
                {allowed.has('rejected') && (
                  <Button
                    danger
                    icon={<CloseCircleOutlined />}
                    onClick={() => setRejectModalOpen(true)}
                    data-testid="btn-open-reject"
                  >
                    标记不合适
                  </Button>
                )}
                {detail.allowed_transitions.length === 0 && (
                  <Tag color={detail.status === 'hired' ? 'success' : 'error'}>
                    终态（{STATUS_META[detail.status]?.label}），不可再流转
                  </Tag>
                )}
              </Space>
              {detail.reject_reason && (
                <Alert
                  style={{ marginTop: 10 }}
                  type="error"
                  showIcon
                  message={`淘汰理由：${detail.reject_reason}`}
                />
              )}
              {detail.handoff_reason && (
                <Alert
                  style={{ marginTop: 10 }}
                  type="info"
                  showIcon
                  message={`转人工备注：${detail.handoff_reason}`}
                />
              )}
            </Card>

            {/* 3. Eligibility Screening Suggestions (✓ / !) */}
            <Card size="small" title="资格初筛建议（✓ 通过 / ! 需人工复核）" style={{ borderRadius: 10 }}>
              <List
                size="small"
                dataSource={detail.eligibility_checks}
                renderItem={(item) => (
                  <List.Item style={{ padding: '6px 0' }}>
                    <Space>
                      {item.status === 'pass' ? (
                        <CheckCircleFilled style={{ color: '#16a34a', fontSize: 16 }} />
                      ) : (
                        <ExclamationCircleFilled
                          style={{ color: item.status === 'fail' ? '#dc2626' : '#d97706', fontSize: 16 }}
                        />
                      )}
                      <Tag color={item.status === 'pass' ? 'success' : item.status === 'fail' ? 'error' : 'warning'}>
                        {item.symbol} {item.label}
                      </Tag>
                      <Text>{item.detail}</Text>
                    </Space>
                  </List.Item>
                )}
              />
            </Card>

            {/* 4. AI Dialog Summary */}
            <Card size="small" title="AI 对话摘要与关键问答（任务 1 契约输出）" style={{ borderRadius: 10 }}>
              <Paragraph style={{ marginBottom: 10 }}>{detail.ai_summary || '暂无摘要'}</Paragraph>
              {detail.dialog_highlights.length > 0 && (
                <Descriptions column={1} size="small" bordered>
                  {detail.dialog_highlights.map((qa, idx) => (
                    <Descriptions.Item key={idx} label={`问：${qa.q}`}>
                      答：{qa.a}
                    </Descriptions.Item>
                  ))}
                </Descriptions>
              )}
            </Card>

            {/* 5. Editable AI-Collected Fields with Field-Level Audit Trail */}
            <Card size="small" title="AI 建档字段（7 项信息可编辑 · 修改自动留痕）" style={{ borderRadius: 10 }}>
              <Form form={form} layout="vertical" size="small">
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                  <Form.Item name="birth_ym" label="出生年月 (YYYY-MM)">
                    <Input placeholder="例如 1995-04" />
                  </Form.Item>
                  <Form.Item name="area_text" label="意向片区（到街道级）">
                    <Input placeholder="例如 浦东新区张江镇" />
                  </Form.Item>
                  <Form.Item name="job_type" label="求职类型">
                    <Select
                      options={[
                        { value: 'fulltime', label: '全职专送 (fulltime)' },
                        { value: 'parttime', label: '兼职众包 (parttime)' },
                        { value: 'undecided', label: '待定 (undecided)' },
                      ]}
                    />
                  </Form.Item>
                  <Form.Item name="health_cert" label="健康证状态">
                    <Select
                      options={[
                        { value: 'holding', label: '已持证 (holding)' },
                        { value: 'processing', label: '办理中 (processing)' },
                        { value: 'none', label: '暂无 (none)' },
                        { value: 'unknown', label: '未知 (unknown)' },
                      ]}
                    />
                  </Form.Item>
                  <Form.Item name="start_text" label="期望到岗时间">
                    <Input placeholder="例如 明天即可到岗" />
                  </Form.Item>
                  <Form.Item name="station_id" label="意向站点">
                    <Select
                      allowClear
                      options={stations.map((s) => ({
                        value: s.id,
                        label: `${s.name}（余 ${s.open_quota}）`,
                      }))}
                    />
                  </Form.Item>
                  <Form.Item name="has_ebike" label="是否自备电动车" valuePropName="checked">
                    <Switch checkedChildren="有车" unCheckedChildren="无车" />
                  </Form.Item>
                  <Form.Item name="experience_text" label="配送经验">
                    <Input placeholder="例如 2 年专送外卖经验" />
                  </Form.Item>
                </div>
                <Form.Item name="edit_reason" label="修改留痕说明">
                  <Input placeholder="请填写本次修改原因（将写入字段审计记录）" />
                </Form.Item>
                <Button type="primary" icon={<SaveOutlined />} loading={saving} onClick={handleSaveFields}>
                  保存字段修改并写入留痕
                </Button>
              </Form>

              <Divider style={{ margin: '14px 0' }} />
              <Space style={{ marginBottom: 8 }}>
                <HistoryOutlined />
                <Text strong>字段修改留痕（共 {detail.field_edits.length} 条）</Text>
              </Space>
              {detail.field_edits.length === 0 ? (
                <Text type="secondary">暂无人工修改记录</Text>
              ) : (
                <Timeline
                  items={detail.field_edits.slice(0, 8).map((e) => ({
                    children: (
                      <div style={{ fontSize: 12 }}>
                        <Text strong>{e.field_name}</Text>：
                        <Text delete type="secondary">
                          {e.old_value ?? '(空)'}
                        </Text>{' '}
                        → <Text type="success">{e.new_value ?? '(空)'}</Text>
                        <br />
                        <Text type="secondary">
                          {e.editor_name} ({e.editor_emp_no}) · {dayjs(e.edited_at).format('YYYY-MM-DD HH:mm')} · 原因：
                          {e.edit_reason || '常规核实'}
                        </Text>
                      </div>
                    ),
                  }))}
                />
              )}
            </Card>
          </Space>
        )}
      </Drawer>

      {/* Modal 1: Reveal Full Phone (Mandatory Reason -> Vault detokenize) */}
      <Modal
        title="查看完整手机号（经保险箱 detokenize 审计）"
        open={revealModalOpen}
        onCancel={() => {
          setRevealModalOpen(false);
          setRevealReason('');
        }}
        onOk={handleRevealSubmit}
        okText="提交理由并查看一次"
        okButtonProps={{ disabled: revealReason.trim().length < 2, loading: revealLoading }}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={10}>
          <Alert
            type="info"
            showIcon
            message="安全提示：查看完整号码必须填写业务理由；本次调用将写入 Task 5 保险箱审计日志，明文仅临时展示且不在浏览器本地缓存。"
          />
          <Input.TextArea
            rows={3}
            value={revealReason}
            onChange={(e) => setRevealReason(e.target.value)}
            placeholder="必填：请输入查看理由（例如：电话联系候选人确认明日到站面试路线）"
            data-testid="input-reveal-reason"
          />
        </Space>
      </Modal>

      {/* Modal 2: Mark Rejected (Mandatory Reason Guard!) */}
      <Modal
        title="标记不合适（必须填写淘汰理由）"
        open={rejectModalOpen}
        onCancel={() => {
          setRejectModalOpen(false);
          setRejectReason('');
        }}
        onOk={handleRejectSubmit}
        okText="确认标记不合适"
        okButtonProps={{
          danger: true,
          disabled: rejectReason.trim().length === 0,
          loading: rejectLoading,
          ...({ 'data-testid': 'btn-confirm-reject' } as object),
        }}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={10}>
          <Alert
            type="warning"
            showIcon
            message="淘汰操作由人工最终确认，且不填写理由无法提交（前后端双重校验）。"
          />
          <Input.TextArea
            rows={3}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder="必填：请填写不合适原因（例如：候选人明确表示暂不考虑配送岗位 / 未达上岗要求）"
            data-testid="input-reject-reason"
          />
          {rejectReason.trim().length === 0 && (
            <Text type="danger" style={{ fontSize: 12 }}>
              * 请填写具体理由后方可提交
            </Text>
          )}
        </Space>
      </Modal>

      {/* Modal 3: Handoff */}
      <Modal
        title="转人工跟进（触发 handoff.requested 事件）"
        open={handoffModalOpen}
        onCancel={() => setHandoffModalOpen(false)}
        onOk={async () => {
          await handleTransition('handoff', { reason: handoffReason || '专员登记人工深度跟进' });
          setHandoffModalOpen(false);
          setHandoffReason('');
        }}
      >
        <Input.TextArea
          rows={3}
          value={handoffReason}
          onChange={(e) => setHandoffReason(e.target.value)}
          placeholder="填写转人工跟进备注（如：需解释租车补贴政策）"
        />
      </Modal>

      {/* Modal 4: Confirm Interview Booking (Haversine Recommended Stations + Slots) */}
      <Modal
        title="确认面试预约（按距离 + 剩余名额智能推荐站点）"
        open={bookModalOpen}
        width={620}
        onCancel={() => setBookModalOpen(false)}
        onOk={handleConfirmBooking}
        okText="确认预约并锁定名额"
        confirmLoading={bookLoading}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={12}>
          <div>
            <Text strong>1. 选择推荐站点：</Text>
            <Select
              style={{ width: '100%', marginTop: 6 }}
              value={selectedStationId}
              onChange={(val) => {
                setSelectedStationId(val);
                const found = recommended.find((r) => r.station.id === val);
                const slot = found?.bookable_slots.find((s) => s.available);
                setSelectedSlotStart(slot ? slot.slot_start : '');
              }}
              options={recommended.map((r) => ({
                value: r.station.id,
                disabled: r.station.open_quota <= 0,
                label: `${r.station.name} · 距 ${r.distance_km}km · 余名额 ${r.station.open_quota} · 推荐分 ${r.score}`,
              }))}
            />
          </div>
          {activeStationRec && (
            <div>
              <Text strong>2. 选择可约面试时段（次日）：</Text>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>
                {activeStationRec.bookable_slots.map((slot) => (
                  <Button
                    key={slot.slot_start}
                    type={selectedSlotStart === slot.slot_start ? 'primary' : 'default'}
                    disabled={!slot.available}
                    size="small"
                    onClick={() => setSelectedSlotStart(slot.slot_start)}
                  >
                    {slot.label}（余 {slot.remaining}）
                  </Button>
                ))}
              </div>
            </div>
          )}
          <Input
            value={bookNotes}
            onChange={(e) => setBookNotes(e.target.value)}
            placeholder="预约备注（可选）"
          />
        </Space>
      </Modal>
    </>
  );
};
