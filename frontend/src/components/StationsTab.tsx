import React, { useEffect, useState } from 'react';
import {
  Button,
  Card,
  InputNumber,
  Modal,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import { CompassOutlined, EditOutlined, ReloadOutlined, ShopOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { api } from '../api/client';
import type { StationItem, StationRecommendationItem } from '../types/api';

const { Text } = Typography;

interface StationsTabProps {
  stations: StationItem[];
  onRefreshStations: () => void;
}

export const StationsTab: React.FC<StationsTabProps> = ({ stations, onRefreshStations }) => {
  const [editStation, setEditStation] = useState<StationItem | null>(null);
  const [newQuota, setNewQuota] = useState<number>(10);
  const [newSlotCap, setNewSlotCap] = useState<number>(6);
  const [saving, setSaving] = useState(false);

  // Haversine recommendation tester
  const [lat, setLat] = useState<number>(31.2047);
  const [lng, setLng] = useState<number>(121.6024);
  const [recs, setRecs] = useState<StationRecommendationItem[]>([]);
  const [recLoading, setRecLoading] = useState(false);

  const runRecommend = async (qLat = lat, qLng = lng) => {
    setRecLoading(true);
    try {
      const res = await api.recommendStations(qLat, qLng, dayjs().add(1, 'day').format('YYYY-MM-DD'));
      setRecs(res.items);
    } catch (err) {
      message.error(err instanceof Error ? err.message : '推荐请求失败');
    } finally {
      setRecLoading(false);
    }
  };

  useEffect(() => {
    runRecommend();
  }, [stations]);

  const handleSaveQuota = async () => {
    if (!editStation) return;
    setSaving(true);
    try {
      await api.updateStationQuota(editStation.id, {
        open_quota: newQuota,
        daily_slot_capacity: newSlotCap,
      });
      message.success(`站点「${editStation.name}」名额已更新为 ${newQuota}`);
      setEditStation(null);
      onRefreshStations();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '更新名额失败');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        className="section-card"
        title={
          <Space>
            <ShopOutlined style={{ color: '#2563eb' }} />
            <span>站点与招聘名额管理（支持原子并发扣减）</span>
          </Space>
        }
        extra={
          <Button icon={<ReloadOutlined />} onClick={onRefreshStations}>
            刷新名额
          </Button>
        }
      >
        <Table
          rowKey="id"
          dataSource={stations}
          pagination={false}
          size="middle"
          columns={[
            {
              title: '站点名称 / ID',
              key: 'name',
              render: (_: unknown, s: StationItem) => (
                <Space direction="vertical" size={0}>
                  <Text strong>{s.name}</Text>
                  <Text type="secondary" code style={{ fontSize: 11 }}>
                    {s.id}
                  </Text>
                </Space>
              ),
            },
            { title: '区域', dataIndex: 'district', width: 100 },
            {
              title: '经纬度 (WGS84)',
              key: 'coords',
              width: 170,
              render: (_: unknown, s: StationItem) => (
                <Text code style={{ fontSize: 12 }}>
                  {s.lat.toFixed(4)}, {s.lng.toFixed(4)}
                </Text>
              ),
            },
            {
              title: '剩余可约名额 (open_quota)',
              dataIndex: 'open_quota',
              width: 165,
              render: (val: number) => (
                <Tag color={val > 5 ? 'success' : val > 0 ? 'warning' : 'error'} style={{ fontSize: 13 }}>
                  剩余 {val} 名
                </Tag>
              ),
            },
            {
              title: '单时段上限',
              dataIndex: 'daily_slot_capacity',
              width: 110,
              render: (v: number) => `${v} 人/场`,
            },
            {
              title: '当前已预约',
              dataIndex: 'active_bookings_count',
              width: 110,
              render: (v: number) => <Tag color="blue">{v} 人</Tag>,
            },
            {
              title: '操作',
              key: 'op',
              width: 110,
              render: (_: unknown, s: StationItem) => (
                <Button
                  size="small"
                  icon={<EditOutlined />}
                  onClick={() => {
                    setEditStation(s);
                    setNewQuota(s.open_quota);
                    setNewSlotCap(s.daily_slot_capacity);
                  }}
                >
                  调整名额
                </Button>
              ),
            },
          ]}
        />
      </Card>

      <Card
        className="section-card"
        title={
          <Space>
            <CompassOutlined style={{ color: '#0ea5e9' }} />
            <span>站点智能推荐（Haversine 距离 + 剩余名额综合排序 + 可约时段）</span>
          </Space>
        }
        extra={
          <Space wrap>
            <Button
              size="small"
              onClick={() => {
                setLat(31.2047);
                setLng(121.6024);
                runRecommend(31.2047, 121.6024);
              }}
            >
              浦东张江坐标
            </Button>
            <Button
              size="small"
              onClick={() => {
                setLat(31.1704);
                setLng(121.4095);
                runRecommend(31.1704, 121.4095);
              }}
            >
              徐汇漕河泾坐标
            </Button>
            <InputNumber
              size="small"
              prefix="Lat"
              step={0.01}
              value={lat}
              onChange={(v) => v !== null && setLat(v)}
            />
            <InputNumber
              size="small"
              prefix="Lng"
              step={0.01}
              value={lng}
              onChange={(v) => v !== null && setLng(v)}
            />
            <Button type="primary" size="small" loading={recLoading} onClick={() => runRecommend()}>
              计算推荐排序
            </Button>
          </Space>
        }
      >
        <Table
          rowKey={(r) => r.station.id}
          loading={recLoading}
          dataSource={recs}
          pagination={false}
          size="small"
          columns={[
            {
              title: '推荐排名',
              key: 'rank',
              width: 85,
              render: (_: unknown, __: StationRecommendationItem, idx: number) => (
                <Tag color={idx === 0 ? 'gold' : 'default'}>#{idx + 1}</Tag>
              ),
            },
            { title: '站点', render: (_: unknown, r: StationRecommendationItem) => <Text strong>{r.station.name}</Text> },
            {
              title: '直线距离',
              dataIndex: 'distance_km',
              width: 110,
              render: (d: number) => `${d.toFixed(2)} km`,
            },
            {
              title: '剩余名额',
              width: 100,
              render: (_: unknown, r: StationRecommendationItem) => (
                <Tag color={r.station.open_quota > 0 ? 'success' : 'error'}>{r.station.open_quota}</Tag>
              ),
            },
            { title: '综合评分', dataIndex: 'score', width: 95 },
            {
              title: '次日可约面试时段',
              render: (_: unknown, r: StationRecommendationItem) => (
                <Space size={4} wrap>
                  {r.bookable_slots.map((slot) => (
                    <Tag key={slot.slot_start} color={slot.available ? 'blue' : 'default'}>
                      {slot.label} (余{slot.remaining})
                    </Tag>
                  ))}
                </Space>
              ),
            },
          ]}
        />
      </Card>

      <Modal
        title={`调整站点名额 · ${editStation?.name || ''}`}
        open={Boolean(editStation)}
        onCancel={() => setEditStation(null)}
        onOk={handleSaveQuota}
        confirmLoading={saving}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={12}>
          <div>
            <Text strong>剩余招聘名额 (open_quota)：</Text>
            <InputNumber min={0} max={5000} style={{ width: '100%', marginTop: 6 }} value={newQuota} onChange={(v) => v !== null && setNewQuota(v)} />
          </div>
          <div>
            <Text strong>单时段最大面试人数：</Text>
            <InputNumber min={1} max={200} style={{ width: '100%', marginTop: 6 }} value={newSlotCap} onChange={(v) => v !== null && setNewSlotCap(v)} />
          </div>
        </Space>
      </Modal>
    </Space>
  );
};
