import React, { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Col,
  Input,
  Progress,
  Row,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
  message,
} from 'antd';
import {
  CheckCircleOutlined,
  ExclamationCircleOutlined,
  LockOutlined,
  ReloadOutlined,
  SearchOutlined,
  TeamOutlined,
  CalendarOutlined,
  BellOutlined,
  ShopOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { api } from '../api/client';
import type { CandidateItem, StaffProfile, StationItem, WorkbenchSummary } from '../types/api';
import { CandidateDrawer, STATUS_META } from './CandidateDrawer';

const { Text } = Typography;

interface CandidatesTabProps {
  staff: StaffProfile;
  stations: StationItem[];
}

const CHANNEL_LABELS: Record<string, string> = {
  qr_scan: '线下扫码',
  wechat_h5: '微信 H5',
  referral: '老骑手内推',
  douyin_ad: '抖音投放',
  '58_job': '58 同城',
  boss_zhipin: '招聘渠道',
  channel_import: '批量导入',
};

export const CandidatesTab: React.FC<CandidatesTabProps> = ({ staff, stations }) => {
  const [summary, setSummary] = useState<WorkbenchSummary | null>(null);
  const [items, setItems] = useState<CandidateItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);

  const [q, setQ] = useState('');
  const [statusFilter, setStatusFilter] = useState<string | undefined>(undefined);
  const [channelFilter, setChannelFilter] = useState<string | undefined>(undefined);
  const [stationFilter, setStationFilter] = useState<string | undefined>(undefined);
  const [onlyMine, setOnlyMine] = useState(false);
  const [page, setPage] = useState(1);

  const [selectedId, setSelectedId] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    try {
      const [sumRes, listRes] = await Promise.all([
        api.getSummary(),
        api.listCandidates({
          q,
          status: statusFilter,
          source_channel: channelFilter,
          station_id: stationFilter,
          assigned_recruiter_id: onlyMine ? staff.user_id : undefined,
          page,
          page_size: 15,
        }),
      ]);
      setSummary(sumRes);
      setItems(listRes.items);
      setTotal(listRes.total);
    } catch (err) {
      message.error(err instanceof Error ? err.message : '加载候选人列表失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [statusFilter, channelFilter, stationFilter, onlyMine, page]);

  const columns = [
    {
      title: '候选人',
      key: 'name',
      width: 120,
      render: (_: unknown, r: CandidateItem) => (
        <Space direction="vertical" size={0}>
          <Text strong>{r.name_masked}</Text>
          <Text type="secondary" style={{ fontSize: 11 }}>
            {r.area_text || r.city}
          </Text>
        </Space>
      ),
    },
    {
      title: '手机号（默认掩码）',
      dataIndex: 'phone_masked',
      width: 155,
      render: (val: string) => (
        <Tooltip title="列表默认脱敏掩码展示，点击详情填写理由后可临时查看完整号码">
          <Space size={4}>
            <LockOutlined style={{ color: '#64748b', fontSize: 12 }} />
            <Text code>{val}</Text>
          </Space>
        </Tooltip>
      ),
    },
    {
      title: '来源渠道',
      dataIndex: 'source_channel',
      width: 110,
      render: (val: string) => <Tag>{CHANNEL_LABELS[val] || val}</Tag>,
    },
    {
      title: '意向站点',
      dataIndex: 'station_name',
      width: 150,
      render: (val: string | null) => val || <Text type="secondary">未指定</Text>,
    },
    {
      title: '当前状态',
      dataIndex: 'status',
      width: 120,
      render: (val: string) => {
        const meta = STATUS_META[val] || { label: val, color: 'default' };
        return <Tag color={meta.color}>{meta.label}</Tag>;
      },
    },
    {
      title: '意向度',
      dataIndex: 'intent_score',
      width: 120,
      render: (val: number) => (
        <Progress
          percent={val}
          size="small"
          strokeColor={val >= 75 ? '#16a34a' : val >= 55 ? '#2563eb' : '#d97706'}
        />
      ),
    },
    {
      title: '初筛建议',
      key: 'eligibility',
      width: 115,
      render: (_: unknown, r: CandidateItem) => {
        const passCnt = r.eligibility_checks.filter((c) => c.status === 'pass').length;
        const warnCnt = r.eligibility_checks.filter((c) => c.status !== 'pass').length;
        return (
          <Space size={6}>
            <Tag icon={<CheckCircleOutlined />} color="success">
              ✓ {passCnt}
            </Tag>
            {warnCnt > 0 && (
              <Tag icon={<ExclamationCircleOutlined />} color="warning">
                ! {warnCnt}
              </Tag>
            )}
          </Space>
        );
      },
    },
    {
      title: '负责人 / 更新时间',
      key: 'owner',
      width: 155,
      render: (_: unknown, r: CandidateItem) => (
        <Space direction="vertical" size={0}>
          <Text style={{ fontSize: 12 }}>{r.assigned_recruiter_name || '待分配'}</Text>
          <Text type="secondary" style={{ fontSize: 11 }}>
            {dayjs(r.updated_at).format('MM-DD HH:mm')}
          </Text>
        </Space>
      ),
    },
    {
      title: '操作',
      key: 'actions',
      fixed: 'right' as const,
      width: 100,
      render: (_: unknown, r: CandidateItem) => (
        <Button
          type="link"
          size="small"
          onClick={() => setSelectedId(r.id)}
          data-testid={`open-candidate-${r.phone_masked}`}
        >
          详情跟进
        </Button>
      ),
    },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {/* KPI Strip */}
      <Row gutter={[14, 14]}>
        <Col xs={12} sm={6}>
          <Card className="kpi-card" size="small">
            <Statistic
              title="候选人总池"
              value={summary?.total_candidates ?? 0}
              prefix={<TeamOutlined style={{ color: '#2563eb' }} />}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card className="kpi-card" size="small">
            <Statistic
              title="待人工跟进 (Handoff)"
              value={summary?.handoff_pending ?? 0}
              valueStyle={{ color: '#d97706' }}
              prefix={<BellOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card className="kpi-card" size="small">
            <Statistic
              title="今日已预约面试"
              value={summary?.today_bookings ?? 0}
              valueStyle={{ color: '#16a34a' }}
              prefix={<CalendarOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card className="kpi-card" size="small">
            <Statistic
              title="站点剩余可约名额"
              value={summary?.total_open_quota ?? 0}
              valueStyle={{ color: '#0ea5e9' }}
              prefix={<ShopOutlined />}
            />
          </Card>
        </Col>
      </Row>

      {/* Filters & Candidate Table */}
      <Card
        className="section-card"
        title="我的候选人（列表手机号默认脱敏掩码）"
        extra={
          <Space>
            <Switch
              checked={onlyMine}
              onChange={(v) => {
                setOnlyMine(v);
                setPage(1);
              }}
              checkedChildren="只看我的"
              unCheckedChildren="全部候选人"
            />
            <Button icon={<ReloadOutlined />} onClick={loadData}>
              刷新
            </Button>
          </Space>
        }
      >
        <Space wrap style={{ marginBottom: 14 }}>
          <Input
            placeholder="搜索掩码手机号 / 姓氏 / 片区"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onPressEnter={() => {
              setPage(1);
              loadData();
            }}
            prefix={<SearchOutlined />}
            style={{ width: 230 }}
            allowClear
          />
          <Select
            placeholder="状态筛选"
            allowClear
            style={{ width: 140 }}
            value={statusFilter}
            onChange={(v) => {
              setStatusFilter(v);
              setPage(1);
            }}
            options={Object.entries(STATUS_META).map(([k, v]) => ({ value: k, label: v.label }))}
          />
          <Select
            placeholder="来源渠道"
            allowClear
            style={{ width: 130 }}
            value={channelFilter}
            onChange={(v) => {
              setChannelFilter(v);
              setPage(1);
            }}
            options={Object.entries(CHANNEL_LABELS).map(([k, v]) => ({ value: k, label: v }))}
          />
          <Select
            placeholder="意向站点"
            allowClear
            style={{ width: 170 }}
            value={stationFilter}
            onChange={(v) => {
              setStationFilter(v);
              setPage(1);
            }}
            options={stations.map((s) => ({ value: s.id, label: s.name }))}
          />
          <Button
            type="primary"
            onClick={() => {
              setPage(1);
              loadData();
            }}
          >
            查询
          </Button>
        </Space>

        <Table
          rowKey="id"
          loading={loading}
          columns={columns}
          dataSource={items}
          size="middle"
          scroll={{ x: 1120 }}
          pagination={{
            current: page,
            pageSize: 15,
            total,
            showTotal: (t) => `共 ${t} 位候选人`,
            onChange: (p) => setPage(p),
          }}
        />
      </Card>

      <CandidateDrawer
        candidateId={selectedId}
        stations={stations}
        onClose={() => setSelectedId(null)}
        onUpdated={loadData}
      />
    </Space>
  );
};
