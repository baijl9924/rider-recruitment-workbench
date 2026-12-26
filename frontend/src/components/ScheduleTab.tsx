import React, { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Col,
  DatePicker,
  Empty,
  Modal,
  Popconfirm,
  Row,
  Segmented,
  Select,
  Space,
  Tag,
  Typography,
  message,
} from 'antd';
import { CalendarOutlined, CheckOutlined, CloseOutlined, ReloadOutlined, SwapOutlined } from '@ant-design/icons';
import dayjs, { type Dayjs } from 'dayjs';
import { api } from '../api/client';
import type { BookingItem, InterviewSchedule, StationItem } from '../types/api';

const { Text } = Typography;

const BOOKING_STATUS_META: Record<string, { label: string; color: string }> = {
  booked: { label: '已预约', color: 'blue' },
  done: { label: '已到站', color: 'success' },
  no_show: { label: '未到站', color: 'orange' },
  cancelled: { label: '已取消', color: 'default' },
};

interface ScheduleTabProps {
  stations: StationItem[];
}

export const ScheduleTab: React.FC<ScheduleTabProps> = ({ stations }) => {
  const [view, setView] = useState<'day' | 'week'>('week');
  const [anchorDate, setAnchorDate] = useState<Dayjs>(dayjs());
  const [stationId, setStationId] = useState<string | undefined>(undefined);
  const [schedule, setSchedule] = useState<InterviewSchedule | null>(null);
  const [loading, setLoading] = useState(false);

  // Reschedule modal
  const [rescheduleTarget, setRescheduleTarget] = useState<BookingItem | null>(null);
  const [newStationId, setNewStationId] = useState<string>('');
  const [newSlotTime, setNewSlotTime] = useState<Dayjs>(dayjs().add(1, 'day').hour(14).minute(0));

  const loadSchedule = async () => {
    setLoading(true);
    try {
      const data = await api.getSchedule(view, anchorDate.format('YYYY-MM-DD'), stationId);
      setSchedule(data);
    } catch (err) {
      message.error(err instanceof Error ? err.message : '加载面试日程失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSchedule();
  }, [view, anchorDate, stationId]);

  const handleAction = async (fn: () => Promise<unknown>, okMsg: string) => {
    try {
      await fn();
      message.success(okMsg);
      loadSchedule();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '操作失败');
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        className="section-card"
        title={
          <Space>
            <CalendarOutlined style={{ color: '#2563eb' }} />
            <span>面试日程（日 / 周视图）</span>
            {schedule && (
              <Tag color="geekblue">
                {schedule.start_date} ~ {schedule.end_date} · 共 {schedule.total_bookings} 场
              </Tag>
            )}
          </Space>
        }
        extra={
          <Space wrap>
            <Segmented
              value={view}
              onChange={(v) => setView(v as 'day' | 'week')}
              options={[
                { label: '日视图', value: 'day' },
                { label: '周视图', value: 'week' },
              ]}
            />
            <DatePicker
              value={anchorDate}
              allowClear={false}
              onChange={(d) => d && setAnchorDate(d)}
            />
            <Button onClick={() => setAnchorDate(dayjs())}>今天</Button>
            <Select
              placeholder="全部站点"
              allowClear
              style={{ width: 170 }}
              value={stationId}
              onChange={setStationId}
              options={stations.map((s) => ({ value: s.id, label: s.name }))}
            />
            <Button icon={<ReloadOutlined />} loading={loading} onClick={loadSchedule}>
              刷新
            </Button>
          </Space>
        }
      >
        {schedule && (
          <Row gutter={[12, 12]}>
            {schedule.days.map((dayGroup) => {
              const isToday = dayGroup.date === dayjs().format('YYYY-MM-DD');
              return (
                <Col
                  key={dayGroup.date}
                  xs={24}
                  md={view === 'day' ? 24 : 12}
                  xl={view === 'day' ? 24 : 6}
                >
                  <div
                    className="schedule-day-col"
                    style={isToday ? { borderColor: '#2563eb', boxShadow: '0 0 0 1px #bfdbfe' } : undefined}
                  >
                    <Space style={{ justifyContent: 'space-between', width: '100%', marginBottom: 10 }}>
                      <Space>
                        <Text strong>{dayGroup.date}</Text>
                        <Tag color={isToday ? 'blue' : 'default'}>
                          {dayGroup.weekday}
                          {isToday ? ' · 今天' : ''}
                        </Tag>
                      </Space>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {dayGroup.bookings.length} 场
                      </Text>
                    </Space>

                    {dayGroup.bookings.length === 0 ? (
                      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无面试安排" />
                    ) : (
                      dayGroup.bookings.map((b) => {
                        const meta = BOOKING_STATUS_META[b.status] || { label: b.status, color: 'default' };
                        return (
                          <div key={b.id} className={`schedule-booking-card ${b.status}`}>
                            <Space style={{ justifyContent: 'space-between', width: '100%' }}>
                              <Text strong>
                                {dayjs(b.slot_start).format('HH:mm')} - {dayjs(b.slot_end).format('HH:mm')}
                              </Text>
                              <Tag color={meta.color}>{meta.label}</Tag>
                            </Space>
                            <div style={{ margin: '6px 0' }}>
                              <Text strong>{b.candidate_name_masked || '候选人'}</Text>{' '}
                              <Text code style={{ fontSize: 12 }}>
                                {b.candidate_phone_masked || '138****0000'}
                              </Text>
                              <br />
                              <Text type="secondary" style={{ fontSize: 12 }}>
                                站点：{b.station_name || b.station_id}
                              </Text>
                              {b.notes && (
                                <>
                                  <br />
                                  <Text type="secondary" style={{ fontSize: 11 }}>
                                    备注：{b.notes}
                                  </Text>
                                </>
                              )}
                            </div>
                            {b.status === 'booked' && (
                              <Space size={4} wrap>
                                <Button
                                  size="small"
                                  type="primary"
                                  icon={<CheckOutlined />}
                                  onClick={() =>
                                    handleAction(() => api.completeBooking(b.id, 'done', '已到站面试'), '已标记到站完成')
                                  }
                                >
                                  到站
                                </Button>
                                <Button
                                  size="small"
                                  icon={<SwapOutlined />}
                                  onClick={() => {
                                    setRescheduleTarget(b);
                                    setNewStationId(b.station_id);
                                    setNewSlotTime(dayjs(b.slot_start).add(1, 'day'));
                                  }}
                                >
                                  改约
                                </Button>
                                <Popconfirm
                                  title="取消预约并释放站点名额？"
                                  onConfirm={() =>
                                    handleAction(() => api.cancelBooking(b.id, '工作台取消预约'), '已取消并释放站点名额')
                                  }
                                >
                                  <Button size="small" danger icon={<CloseOutlined />}>
                                    取消
                                  </Button>
                                </Popconfirm>
                              </Space>
                            )}
                          </div>
                        );
                      })
                    )}
                  </div>
                </Col>
              );
            })}
          </Row>
        )}
      </Card>

      <Modal
        title="改约面试时段 / 站点（原子释放与扣减名额）"
        open={Boolean(rescheduleTarget)}
        onCancel={() => setRescheduleTarget(null)}
        onOk={() => {
          if (!rescheduleTarget) return;
          handleAction(
            () =>
              api.rescheduleBooking(rescheduleTarget.id, {
                station_id: newStationId,
                slot_start: newSlotTime.toISOString(),
                notes: '工作台改约',
              }),
            '改约成功，名额已同步更新',
          ).then(() => setRescheduleTarget(null));
        }}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={12}>
          <div>
            <Text strong>目标站点：</Text>
            <Select
              style={{ width: '100%', marginTop: 6 }}
              value={newStationId}
              onChange={setNewStationId}
              options={stations.map((s) => ({ value: s.id, label: `${s.name}（余 ${s.open_quota}）` }))}
            />
          </div>
          <div>
            <Text strong>新面试时间：</Text>
            <DatePicker
              showTime={{ format: 'HH:mm' }}
              format="YYYY-MM-DD HH:mm"
              style={{ width: '100%', marginTop: 6 }}
              value={newSlotTime}
              onChange={(d) => d && setNewSlotTime(d)}
            />
          </div>
        </Space>
      </Modal>
    </Space>
  );
};
