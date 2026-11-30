-- ============================================================================
-- 销售体系测试数据种子（数据权限 Data Scope 专项）
-- ============================================================================
--
-- 用途：为本机 console_local_db 灌入销售角色/权限/用户/订单测试数据，
--       用于验证数据权限（Data Scope）5 档隔离效果，可按需自行调整后重跑。
--
-- 前置条件：已执行 sql/init.sql（含 departments/role_dept_scopes/orders 表、
--           users.dept_id、roles.data_scope 字段及 api:order:* / menu:order 权限种子）。
--
-- 幂等性：全部语句可重复执行，不会产生重复数据（ON CONFLICT / NOT EXISTS 守卫）。
--         误删部分数据后重跑本文件即可自动补齐。
--
-- 执行方式：
--   psql -h localhost -U postgres -d console_local_db -f sql/seed_sales_test_data.sql
--   （或用 Navicat 等工具直接运行本文件）
--
-- 测试账号（密码统一 password123，与现有种子账号一致）：
--   沈云舟 sales.director@example.com  销售总监   DEPT_AND_CHILD  可见 19 条
--   林嘉树 sales.m1@example.com        一部经理   DEPT            可见 8 条
--   何静仪 sales.m2@example.com        二部经理   DEPT            可见 8 条
--   周子昂 sales.zhou@example.com      一部专员   SELF            可见 3 条
--   吴晓萌 sales.wu@example.com        一部专员   SELF            可见 3 条
--   郑一鸣 sales.zheng@example.com     二部专员   SELF            可见 3 条
--   冯蕾   sales.feng@example.com      二部专员   SELF            可见 3 条
--   陈知遥 sales.ops@example.com       销售运营   CUSTOM{3,4,5}   可见 16 条
--   管理员 admin@example.com           ——        ALL             可见 19 条
--
-- 预期可见性：DEPT_AND_CHILD(2)=19；DEPT(3)=8、DEPT(4)=8；SELF 各 3；
--             CUSTOM{3,4,5}=16（不含销售中心直属 3 条）。
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- 1. 部门树（固定 id，与总部 id=1 衔接；path 为物化路径）
-- ----------------------------------------------------------------------------
INSERT INTO departments (id, name, parent_id, path)
VALUES
    (2, '销售中心', 1, '/1/2/'),
    (3, '销售一部', 2, '/1/2/3/'),
    (4, '销售二部', 2, '/1/2/4/'),
    (5, '销售支持组', 2, '/1/2/5/')
ON CONFLICT (id) DO NOTHING;

-- ----------------------------------------------------------------------------
-- 2. 销售角色（挂 roles.data_scope，5 档制见 docs/数据权限设计方案.md）
-- ----------------------------------------------------------------------------
INSERT INTO roles (name, display_name, description, is_active, is_editable, is_deletable, data_scope)
VALUES
    ('sales_director', '销售总监',   '销售条线负责人：本部门及以下订单可见',                      TRUE, TRUE, TRUE, 'DEPT_AND_CHILD'),
    ('sales_manager',  '销售部经理', '销售部门主管：本部门订单可见',                              TRUE, TRUE, TRUE, 'DEPT'),
    ('sales_rep',      '销售专员',   '销售人员：仅本人创建的订单可见',                            TRUE, TRUE, TRUE, 'SELF'),
    ('sales_ops',      '销售运营',   '销售运营：CUSTOM 授权部门（一/二部、支持组）订单可见',       TRUE, TRUE, TRUE, 'CUSTOM')
ON CONFLICT (name) DO NOTHING;

-- ----------------------------------------------------------------------------
-- 3. 角色功能权限授权（api:order:* + menu:order，权限码由 init.sql 种子提供）
-- ----------------------------------------------------------------------------
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM (VALUES
    ('sales_director', 'api:order:read'),
    ('sales_director', 'api:order:create'),
    ('sales_director', 'api:order:update'),
    ('sales_director', 'api:order:delete'),
    ('sales_director', 'menu:order'),
    ('sales_manager',  'api:order:read'),
    ('sales_manager',  'api:order:create'),
    ('sales_manager',  'api:order:update'),
    ('sales_manager',  'menu:order'),
    ('sales_rep',      'api:order:read'),
    ('sales_rep',      'api:order:create'),
    ('sales_rep',      'menu:order'),
    ('sales_ops',      'api:order:read'),
    ('sales_ops',      'menu:order')
) AS perm_grant(role_name, perm_name)
JOIN roles r ON r.name = perm_grant.role_name
JOIN permissions p ON p.name = perm_grant.perm_name
ON CONFLICT DO NOTHING;

-- ----------------------------------------------------------------------------
-- 4. sales_ops 的 CUSTOM 授权部门集合（销售一部/二部/支持组）
-- ----------------------------------------------------------------------------
INSERT INTO role_dept_scopes (role_id, dept_id)
SELECT r.id, d.id
FROM roles r
JOIN departments d ON d.id IN (3, 4, 5)
WHERE r.name = 'sales_ops'
ON CONFLICT DO NOTHING;

-- ----------------------------------------------------------------------------
-- 5. 销售用户（密码统一 password123 的 bcrypt 哈希）+ 归属部门
-- ----------------------------------------------------------------------------
INSERT INTO users (name, email, password, description, is_active, is_editable, is_deletable, dept_id)
VALUES
    ('沈云舟', 'sales.director@example.com', '$2b$12$JGjZd9ZHamlxQh.8zUvWGOGi.rlJtmZTXd.2l30B0QuC03DAaqiP6', '销售体系测试账号（销售中心）', TRUE, TRUE, FALSE, 2),
    ('林嘉树', 'sales.m1@example.com',       '$2b$12$JGjZd9ZHamlxQh.8zUvWGOGi.rlJtmZTXd.2l30B0QuC03DAaqiP6', '销售体系测试账号（销售一部）', TRUE, TRUE, FALSE, 3),
    ('何静仪', 'sales.m2@example.com',       '$2b$12$JGjZd9ZHamlxQh.8zUvWGOGi.rlJtmZTXd.2l30B0QuC03DAaqiP6', '销售体系测试账号（销售二部）', TRUE, TRUE, FALSE, 4),
    ('周子昂', 'sales.zhou@example.com',     '$2b$12$JGjZd9ZHamlxQh.8zUvWGOGi.rlJtmZTXd.2l30B0QuC03DAaqiP6', '销售体系测试账号（销售一部）', TRUE, TRUE, FALSE, 3),
    ('吴晓萌', 'sales.wu@example.com',       '$2b$12$JGjZd9ZHamlxQh.8zUvWGOGi.rlJtmZTXd.2l30B0QuC03DAaqiP6', '销售体系测试账号（销售一部）', TRUE, TRUE, FALSE, 3),
    ('郑一鸣', 'sales.zheng@example.com',    '$2b$12$JGjZd9ZHamlxQh.8zUvWGOGi.rlJtmZTXd.2l30B0QuC03DAaqiP6', '销售体系测试账号（销售二部）', TRUE, TRUE, FALSE, 4),
    ('冯蕾',   'sales.feng@example.com',     '$2b$12$JGjZd9ZHamlxQh.8zUvWGOGi.rlJtmZTXd.2l30B0QuC03DAaqiP6', '销售体系测试账号（销售二部）', TRUE, TRUE, FALSE, 4),
    ('陈知遥', 'sales.ops@example.com',      '$2b$12$JGjZd9ZHamlxQh.8zUvWGOGi.rlJtmZTXd.2l30B0QuC03DAaqiP6', '销售体系测试账号（销售中心）', TRUE, TRUE, FALSE, 2)
ON CONFLICT (email) DO NOTHING;

-- ----------------------------------------------------------------------------
-- 6. 用户-角色绑定
-- ----------------------------------------------------------------------------
INSERT INTO user_roles (user_id, role_id)
SELECT u.id, r.id
FROM (VALUES
    ('sales.director@example.com', 'sales_director'),
    ('sales.m1@example.com',       'sales_manager'),
    ('sales.m2@example.com',       'sales_manager'),
    ('sales.zhou@example.com',     'sales_rep'),
    ('sales.wu@example.com',       'sales_rep'),
    ('sales.zheng@example.com',    'sales_rep'),
    ('sales.feng@example.com',     'sales_rep'),
    ('sales.ops@example.com',      'sales_ops')
) AS bind(email, role_name)
JOIN users u ON u.email = bind.email
JOIN roles r ON r.name = bind.role_name
ON CONFLICT DO NOTHING;

-- ----------------------------------------------------------------------------
-- 7. 订单测试数据（owner_user_uuid + dept_id 创建时快照固化，调岗不追溯）
-- ----------------------------------------------------------------------------
INSERT INTO orders (owner_user_uuid, dept_id, title, amount, status, remark)
SELECT u.uuid, u.dept_id, o.title, o.amount, o.status, o.remark
FROM (VALUES
    ('sales.zhou@example.com',      '星辰科技-年度软件授权续约',   128000.00, 'completed',  '销售人员：周子昂（销售一部）'),
    ('sales.zhou@example.com',      '蓝海物流-仓储系统二期',       86500.00,  'processing', '销售人员：周子昂（销售一部）'),
    ('sales.zhou@example.com',      '远航传媒-数据大屏采购',       42000.00,  'pending',    '销售人员：周子昂（销售一部）'),
    ('sales.wu@example.com',        '恒信银行-风控接口扩容',       156000.00, 'processing', '销售人员：吴晓萌（销售一部）'),
    ('sales.wu@example.com',        '悦榕酒店-会员小程序开发',     73800.00,  'completed',  '销售人员：吴晓萌（销售一部）'),
    ('sales.wu@example.com',        '青云资本-行情终端订阅',       39800.00,  'cancelled',  '销售人员：吴晓萌（销售一部）'),
    ('sales.zheng@example.com',     '铁工机械-设备物联网改造',     210000.00, 'processing', '销售人员：郑一鸣（销售二部）'),
    ('sales.zheng@example.com',     '绿源农业-溯源平台建设',       96500.00,  'completed',  '销售人员：郑一鸣（销售二部）'),
    ('sales.zheng@example.com',     '南山医院-预约系统升级',       58200.00,  'pending',    '销售人员：郑一鸣（销售二部）'),
    ('sales.feng@example.com',      '海联航运-调度中心项目',       178000.00, 'completed',  '销售人员：冯蕾（销售二部）'),
    ('sales.feng@example.com',      '西谷电子-产线检测系统',       82400.00,  'pending',    '销售人员：冯蕾（销售二部）'),
    ('sales.feng@example.com',      '宏图教育-在线课堂扩容',       31600.00,  'cancelled',  '销售人员：冯蕾（销售二部）'),
    ('sales.m1@example.com',        '销售一部-重点客户框架协议',   320000.00, 'processing', '部门经理：林嘉树（销售一部）'),
    ('sales.m1@example.com',        '销售一部-Q4 冲刺专项采购',    98000.00,  'pending',    '部门经理：林嘉树（销售一部）'),
    ('sales.m2@example.com',        '销售二部-重点客户框架协议',   288000.00, 'completed',  '部门经理：何静仪（销售二部）'),
    ('sales.m2@example.com',        '销售二部-Q4 冲刺专项采购',    112000.00, 'processing', '部门经理：何静仪（销售二部）'),
    ('sales.director@example.com',  '销售中心-大区联营试点合同',   500000.00, 'processing', '销售总监：沈云舟（销售中心）'),
    ('sales.director@example.com',  '销售中心-年度渠道返点结算',   150000.00, 'completed',  '销售总监：沈云舟（销售中心）'),
    ('sales.ops@example.com',       '销售运营-数据看板服务采购',   46000.00,  'completed',  '销售运营：陈知遥（销售中心）')
) AS o(owner_email, title, amount, status, remark)
JOIN users u ON u.email = o.owner_email
WHERE NOT EXISTS (
    SELECT 1 FROM orders existing
    WHERE existing.owner_user_uuid = u.uuid AND existing.title = o.title
);

COMMIT;

-- ----------------------------------------------------------------------------
-- 8. 快速自检：应返回 19 条订单、8 个销售用户、4 个销售角色
-- ----------------------------------------------------------------------------
SELECT 'orders' AS item, count(*) AS n FROM orders
UNION ALL
SELECT 'sales_users', count(*) FROM users WHERE email LIKE 'sales.%@example.com'
UNION ALL
SELECT 'sales_roles', count(*) FROM roles WHERE name LIKE 'sales%';
