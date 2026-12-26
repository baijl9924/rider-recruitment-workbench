import React, { useEffect, useState } from 'react';
import { Button, Card, Space, Table, Tag, Typography, message } from 'antd';
import { ApiOutlined, ReloadOutlined, SafetyCertificateOutlined, SendOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { api } from '../api/client';
import type { OutboxEventItem, VaultAuditItem } from '../types/api';

const { Text } = Typography;

export const OutboxAuditTab: React.FC = () => {
  const [events, setEvents] = useState<OutboxEventItem[]>([]);
  const [audits, setAudits] = useState<VaultAuditItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [dispatching, setDispatching] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [ev, au] = await Promise.all([api.listOutboxEvents(), api.listVaultAudits()]);
      setEvents(ev);
      setAudits(au);
    } catch (err) {
      message.error(err instanceof Error ? err.message : '加载事件与审计日志失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleDispatch = async () => {
    setDispatching(true);
    try {
      const res = await api.dispatchOutbox();
      message.success(
        `分发完成：处理 ${res.processed_events} 条，成功 ${res.delivered_count}，重试 ${res.retried_count}`,
      );
      loadAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '触发推送失败');
    } finally {
      setDispatching(false);
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        className="section-card"
        title={
          <Space>
            <ApiOutlined style={{ color: '#2563eb' }} />
            <span>Transactional Outbox 事件队列与 HMAC-SHA256 Webhook 推送</span>
          </Space>
        }
        extra={
          <Space>
            <Button type="primary" size="small" icon={<SendOutlined />} loading={dispatching} onClick={handleDispatch}>
              立即推送待发事件
            </Button>
            <Button size="small" icon={<ReloadOutlined />} loading={loading} onClick={loadAll}>
              刷新
            </Button>
          </Space>
        }
      >
        <Table
          rowKey="id"
          loading={loading}
          dataSource={events}
          size="small"
          pagination={{ pageSize: 8 }}
          columns={[
            {
              title: '事件类型',
              dataIndex: 'event_type',
              width: 170,
              render: (v: string) => <Tag color="blue">{v}</Tag>,
            },
            {
              title: '幂等键 (idempotency_key)',
              dataIndex: 'idempotency_key',
              width: 240,
              render: (v: string) => (
                <Text code style={{ fontSize: 11 }}>
                  {v}
                </Text>
              ),
            },
            {
              title: '投递状态',
              dataIndex: 'status',
              width: 110,
              render: (v: string) => (
                <Tag color={v === 'delivered' ? 'success' : v === 'dead_letter' ? 'error' : 'processing'}>{v}</Tag>
              ),
            },
            {
              title: '重试次数',
              render: (_: unknown, r: OutboxEventItem) => `${r.attempt_count} / ${r.max_attempts}`,
              width: 90,
            },
            {
              title: '产生时间',
              dataIndex: 'created_at',
              width: 155,
              render: (v: string) => dayjs(v).format('YYYY-MM-DD HH:mm:ss'),
            },
          ]}
        />
      </Card>

      <Card
        className="section-card"
        title={
          <Space>
            <SafetyCertificateOutlined style={{ color: '#16a34a' }} />
            <span>Task 5 保险箱 Mock · 明文查看 (detokenize) 审计记录</span>
          </Space>
        }
      >
        <Table
          rowKey="id"
          loading={loading}
          dataSource={audits}
          size="small"
          pagination={{ pageSize: 8 }}
          columns={[
            {
              title: '操作人',
              render: (_: unknown, r: VaultAuditItem) => `${r.actor_name} (${r.actor_emp_no})`,
              width: 165,
            },
            { title: '角色', dataIndex: 'actor_role', width: 110, render: (v: string) => <Tag>{v}</Tag> },
            {
              title: '结果',
              dataIndex: 'outcome',
              width: 90,
              render: (v: string) => <Tag color={v === 'allowed' ? 'success' : 'error'}>{v}</Tag>,
            },
            { title: '填写理由', dataIndex: 'reason' },
            {
              title: 'Token',
              dataIndex: 'token',
              width: 180,
              render: (v: string) => (
                <Text code style={{ fontSize: 11 }}>
                  {v.slice(0, 18)}…
                </Text>
              ),
            },
            {
              title: '审计时间',
              dataIndex: 'created_at',
              width: 155,
              render: (v: string) => dayjs(v).format('YYYY-MM-DD HH:mm:ss'),
            },
          ]}
        />
      </Card>
    </Space>
  );
};
