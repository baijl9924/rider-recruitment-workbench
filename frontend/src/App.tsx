import React, { useEffect, useState } from 'react';
import { Button, Layout, Menu, Space, Tag, Typography, Watermark } from 'antd';
import {
  ApiOutlined,
  CalendarOutlined,
  CloudUploadOutlined,
  LogoutOutlined,
  ShopOutlined,
  TeamOutlined,
  UserOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { api, setAuthToken } from './api/client';
import type { StaffProfile, StationItem } from './types/api';
import { LoginGate } from './components/LoginGate';
import { CandidatesTab } from './components/CandidatesTab';
import { ScheduleTab } from './components/ScheduleTab';
import { StationsTab } from './components/StationsTab';
import { LeadsTab } from './components/LeadsTab';
import { OutboxAuditTab } from './components/OutboxAuditTab';

const { Sider, Content } = Layout;
const { Text } = Typography;

type TabKey = 'candidates' | 'schedule' | 'stations' | 'leads' | 'outbox';

export const App: React.FC = () => {
  const [staff, setStaff] = useState<StaffProfile | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>('candidates');
  const [stations, setStations] = useState<StationItem[]>([]);

  const loadStations = async () => {
    try {
      const data = await api.listStations();
      setStations(data);
    } catch {
      // handled on tab level
    }
  };

  useEffect(() => {
    if (staff) {
      loadStations();
    }
  }, [staff]);

  const handleLogin = (token: string, profile: StaffProfile) => {
    setAuthToken(token);
    setStaff(profile);
  };

  const handleLogout = () => {
    setAuthToken('');
    setStaff(null);
  };

  if (!staff) {
    return <LoginGate onLogin={handleLogin} />;
  }

  const todayStr = dayjs().format('YYYY-MM-DD');
  const watermarkLine = `${staff.name} · ${staff.emp_no} · ${todayStr}`;

  return (
    <Watermark
      content={[watermarkLine, '骑手招聘工作台 · 内部数据严禁外传']}
      font={{ color: 'rgba(15, 23, 42, 0.11)', fontSize: 13, fontWeight: 500 }}
      gap={[110, 88]}
      rotate={-20}
      zIndex={1200}
    >
      <Layout style={{ minHeight: '100vh', background: '#f4f6f9' }}>
        <header className="workbench-header">
          <div className="workbench-brand">
            <span className="workbench-logo-dot">骑</span>
            <span>骑手招聘工作台</span>
            <Tag color="blue" style={{ marginLeft: 4 }}>
              任务 3/5 · Contract v1
            </Tag>
          </div>
          <Space size={12}>
            <Tag color="geekblue" icon={<UserOutlined />}>
              {staff.name} · {staff.emp_no} ({staff.role})
            </Tag>
            <Text style={{ color: '#94a3b8', fontSize: 12 }}>水印已激活：{watermarkLine}</Text>
            <Button size="small" ghost icon={<LogoutOutlined />} onClick={handleLogout}>
              切换账号
            </Button>
          </Space>
        </header>

        <Layout style={{ background: 'transparent' }}>
          <Sider
            width={215}
            theme="light"
            style={{ borderRight: '1px solid #e2e8f0', paddingTop: 12 }}
          >
            <Menu
              mode="inline"
              selectedKeys={[activeTab]}
              onClick={(e) => setActiveTab(e.key as TabKey)}
              items={[
                { key: 'candidates', icon: <TeamOutlined />, label: '我的候选人' },
                { key: 'schedule', icon: <CalendarOutlined />, label: '面试日程（日/周）' },
                { key: 'stations', icon: <ShopOutlined />, label: '站点与名额管理' },
                { key: 'leads', icon: <CloudUploadOutlined />, label: '线索池与批量导入' },
                { key: 'outbox', icon: <ApiOutlined />, label: '事件 Outbox 与审计' },
              ]}
            />
          </Sider>

          <Content style={{ padding: 20, maxWidth: 1480, width: '100%', margin: '0 auto' }}>
            {activeTab === 'candidates' && <CandidatesTab staff={staff} stations={stations} />}
            {activeTab === 'schedule' && <ScheduleTab stations={stations} />}
            {activeTab === 'stations' && <StationsTab stations={stations} onRefreshStations={loadStations} />}
            {activeTab === 'leads' && <LeadsTab />}
            {activeTab === 'outbox' && <OutboxAuditTab />}
          </Content>
        </Layout>
      </Layout>
    </Watermark>
  );
};

export default App;
