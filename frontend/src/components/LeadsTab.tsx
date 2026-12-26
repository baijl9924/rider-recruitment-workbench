import React, { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Row,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
  Upload,
  message,
} from 'antd';
import { CloudUploadOutlined, InboxOutlined, ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { api } from '../api/client';
import type { LeadImportSummary, LeadItem, RoutingRuleItem } from '../types/api';

const { Text } = Typography;
const { Dragger } = Upload;

const STRATEGY_LABEL: Record<string, { label: string; color: string }> = {
  by_station: { label: '按站点分配', color: 'purple' },
  by_region: { label: '按区域分配', color: 'blue' },
  round_robin: { label: '轮询分配', color: 'cyan' },
};

export const LeadsTab: React.FC = () => {
  const [leads, setLeads] = useState<LeadItem[]>([]);
  const [totalLeads, setTotalLeads] = useState(0);
  const [rules, setRules] = useState<RoutingRuleItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [lastImport, setLastImport] = useState<LeadImportSummary | null>(null);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [lRes, rRes] = await Promise.all([api.listLeads(), api.listRoutingRules()]);
      setLeads(lRes.items);
      setTotalLeads(lRes.total);
      setRules(rRes);
    } catch (err) {
      message.error(err instanceof Error ? err.message : '加载线索池失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleImportDemo = async () => {
    setDemoLoading(true);
    try {
      const res = await api.importDemoLeads();
      setLastImport(res);
      message.success(`导入完成：总计 ${res.total_rows} 条，入库 ${res.imported_count} 条，去重 ${res.duplicate_count} 条`);
      loadAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '导入失败');
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card
            className="section-card"
            title={
              <Space>
                <CloudUploadOutlined style={{ color: '#2563eb' }} />
                <span>渠道线索批量导入（CSV / Excel .xlsx · 按 phone_token 自动去重）</span>
              </Space>
            }
            extra={
              <Button
                type="primary"
                size="small"
                icon={<ThunderboltOutlined />}
                loading={demoLoading}
                onClick={handleImportDemo}
                data-testid="btn-import-demo-100"
              >
                一键导入 100 条合成线索（含 20 条重复）
              </Button>
            }
          >
            <Dragger
              accept=".csv,.xlsx"
              showUploadList={false}
              customRequest={async (opts) => {
                try {
                  const res = await api.importLeadsFile(opts.file as File);
                  setLastImport(res);
                  message.success(`文件导入成功：入库 ${res.imported_count}，去重 ${res.duplicate_count}`);
                  loadAll();
                  opts.onSuccess?.(res);
                } catch (err) {
                  message.error(err instanceof Error ? err.message : '上传导入失败');
                  opts.onError?.(err as Error);
                }
              }}
            >
              <p className="ant-upload-drag-icon">
                <InboxOutlined />
              </p>
              <p className="ant-upload-text">点击或拖拽 `.csv` / `.xlsx` 线索文件到此区域批量导入</p>
              <p className="ant-upload-hint">
                自动经保险箱 tokenize 生成统一 phone_token 去重（兼容连字符 / 空格 / +86 格式），并按优先级执行分配规则
              </p>
            </Dragger>

            {lastImport && (
              <Alert
                style={{ marginTop: 12 }}
                type="success"
                showIcon
                message={`批次 ${lastImport.batch_id} 导入结果：总计 ${lastImport.total_rows} 条 · 成功入库 ${lastImport.imported_count} 条 · phone_token 去重 ${lastImport.duplicate_count} 条`}
                description={
                  <Space wrap style={{ marginTop: 4 }}>
                    <Text strong>命中分配策略：</Text>
                    {Object.entries(lastImport.strategy_breakdown).map(([k, v]) => (
                      <Tag key={k} color={STRATEGY_LABEL[k]?.color || 'default'}>
                        {STRATEGY_LABEL[k]?.label || k}: {v}
                      </Tag>
                    ))}
                  </Space>
                }
              />
            )}
          </Card>
        </Col>

        <Col xs={24} lg={12}>
          <Card
            className="section-card"
            title="线索自动分配规则（按优先级：站点 → 区域 → 轮询）"
            extra={
              <Button size="small" icon={<ReloadOutlined />} onClick={loadAll}>
                刷新
              </Button>
            }
          >
            <Table
              rowKey="id"
              dataSource={rules}
              pagination={false}
              size="small"
              columns={[
                { title: '优先级', dataIndex: 'priority', width: 68 },
                { title: '规则名称', dataIndex: 'name' },
                {
                  title: '策略',
                  dataIndex: 'strategy',
                  width: 105,
                  render: (s: string) => (
                    <Tag color={STRATEGY_LABEL[s]?.color || 'default'}>{STRATEGY_LABEL[s]?.label || s}</Tag>
                  ),
                },
                {
                  title: '轮询游标',
                  dataIndex: 'cursor_index',
                  width: 80,
                },
                {
                  title: '启用',
                  dataIndex: 'is_active',
                  width: 70,
                  render: (active: boolean, r: RoutingRuleItem) => (
                    <Switch
                      size="small"
                      checked={active}
                      onChange={async (checked) => {
                        await api.toggleRoutingRule(r.id, checked);
                        loadAll();
                      }}
                    />
                  ),
                },
              ]}
            />
          </Card>
        </Col>
      </Row>

      <Card className="section-card" title={`线索池明细（当前共 ${totalLeads} 条去重后线索）`}>
        <Table
          rowKey="id"
          loading={loading}
          dataSource={leads}
          size="small"
          pagination={{ pageSize: 10 }}
          columns={[
            { title: '姓氏', dataIndex: 'name_masked', width: 80 },
            {
              title: '手机号（掩码）',
              dataIndex: 'phone_masked',
              width: 135,
              render: (v: string) => <Text code>{v}</Text>,
            },
            {
              title: '去重令牌 (phone_token)',
              dataIndex: 'phone_token',
              width: 185,
              render: (v: string) => (
                <Text type="secondary" code style={{ fontSize: 11 }}>
                  {v.slice(0, 20)}…
                </Text>
              ),
            },
            { title: '渠道', dataIndex: 'source_channel', width: 105, render: (v: string) => <Tag>{v}</Tag> },
            { title: '区域 / 片区', render: (_: unknown, r: LeadItem) => r.area_text || r.region || '-' },
            {
              title: '命中策略',
              dataIndex: 'routing_strategy',
              width: 115,
              render: (s: string) => (
                <Tag color={STRATEGY_LABEL[s]?.color || 'default'}>{STRATEGY_LABEL[s]?.label || s}</Tag>
              ),
            },
            { title: '分配专员', dataIndex: 'assigned_recruiter_name', width: 100 },
            { title: '状态', dataIndex: 'status', width: 90, render: (v: string) => <Tag color="green">{v}</Tag> },
          ]}
        />
      </Card>
    </Space>
  );
};
