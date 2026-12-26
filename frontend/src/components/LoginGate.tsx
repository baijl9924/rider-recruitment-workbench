import React, { useEffect, useState } from 'react';
import { Button, Card, Col, Row, Space, Tag, Typography, message } from 'antd';
import { SafetyCertificateOutlined, UserOutlined } from '@ant-design/icons';
import { api } from '../api/client';
import type { DemoStaffItem, StaffProfile } from '../types/api';

const { Title, Text } = Typography;

interface LoginGateProps {
  onLogin: (token: string, staff: StaffProfile) => void;
}

const ROLE_LABELS: Record<string, { label: string; color: string }> = {
  recruiter: { label: '招聘专员', color: 'blue' },
  station_manager: { label: '站点站长', color: 'purple' },
  ops: { label: '区域运营', color: 'cyan' },
  auditor: { label: '合规审计（只读）', color: 'orange' },
};

export const LoginGate: React.FC<LoginGateProps> = ({ onLogin }) => {
  const [staffList, setStaffList] = useState<DemoStaffItem[]>([]);
  const [loadingId, setLoadingId] = useState<string | null>(null);

  useEffect(() => {
    api
      .getDemoStaff()
      .then(setStaffList)
      .catch(() => {
        setStaffList([
          {
            user_id: 'recruiter_lin',
            name: '林招聘',
            emp_no: 'EMP-1001',
            role: 'recruiter',
            region: '浦东新区',
            station_id: 'st_pudong_01',
            watermark_text: '林招聘 · EMP-1001',
          },
        ]);
      });
  }, []);

  const handleSelect = async (item: DemoStaffItem) => {
    setLoadingId(item.user_id);
    try {
      const res = await api.issueStaffToken(item.user_id, item.role);
      message.success(`欢迎登录：${res.staff.name} (${res.staff.emp_no})`);
      onLogin(res.access_token, res.staff);
    } catch (err) {
      message.error(err instanceof Error ? err.message : '登录失败');
    } finally {
      setLoadingId(null);
    }
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'linear-gradient(135deg, #0f172a 0%, #1e293b 55%, #0f172a 100%)',
        padding: 24,
      }}
    >
      <Card
        style={{ width: 720, maxWidth: '100%', borderRadius: 14, boxShadow: '0 20px 50px rgba(0,0,0,0.35)' }}
      >
        <Space direction="vertical" size={16} style={{ width: '100%' }}>
          <Space align="center">
            <div className="workbench-logo-dot">骑</div>
            <div>
              <Title level={4} style={{ margin: 0 }}>
                骑手招聘 Agent 化信息收集平台 · 招聘工作台（任务 3/5）
              </Title>
              <Text type="secondary">
                Shared Contract v1 · 员工 Bearer JWT 登录 · 登录后自动加载个人防泄密水印
              </Text>
            </div>
          </Space>

          <Row gutter={[12, 12]}>
            {staffList.map((s) => {
              const roleMeta = ROLE_LABELS[s.role] || { label: s.role, color: 'default' };
              return (
                <Col xs={24} sm={12} key={s.user_id}>
                  <Card
                    size="small"
                    hoverable
                    style={{ borderRadius: 10, borderColor: '#e2e8f0' }}
                    onClick={() => handleSelect(s)}
                  >
                    <Space direction="vertical" size={6} style={{ width: '100%' }}>
                      <Space style={{ justifyContent: 'space-between', width: '100%' }}>
                        <Space>
                          <UserOutlined style={{ color: '#2563eb' }} />
                          <Text strong>{s.name}</Text>
                          <Text type="secondary" code>
                            {s.emp_no}
                          </Text>
                        </Space>
                        <Tag color={roleMeta.color}>{roleMeta.label}</Tag>
                      </Space>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        片区：{s.region} · 水印：{s.watermark_text}
                      </Text>
                      <Button
                        type="primary"
                        size="small"
                        block
                        loading={loadingId === s.user_id}
                        data-testid={`login-${s.user_id}`}
                      >
                        以 {s.name} 身份进入工作台
                      </Button>
                    </Space>
                  </Card>
                </Col>
              );
            })}
          </Row>

          <div
            style={{
              background: '#f8fafc',
              borderRadius: 8,
              padding: '10px 14px',
              display: 'flex',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <SafetyCertificateOutlined style={{ color: '#16a34a' }} />
            <Text type="secondary" style={{ fontSize: 12 }}>
              合规声明：本演示环境 100% 使用合成数据；列表默认掩码展示手机号，查看明文须填写理由并记录保险箱审计日志。
            </Text>
          </div>
        </Space>
      </Card>
    </div>
  );
};
