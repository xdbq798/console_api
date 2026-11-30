/*
 Navicat Premium Dump SQL

 Source Server         : 控制台数据库
 Source Server Type    : PostgreSQL
 Source Server Version : 180000 (180000)
 Source Host           : localhost:5432
 Source Catalog        : console_local_db
 Source Schema         : public

 Target Server Type    : PostgreSQL
 Target Server Version : 180000 (180000)
 File Encoding         : 65001

 Date: 05/12/2025 18:01:04
*/


-- ----------------------------
-- Type structure for permission_type
-- ----------------------------
DROP TYPE IF EXISTS "public"."permission_type";
CREATE TYPE "public"."permission_type" AS ENUM (
  'menu',
  'button',
  'api'
);
ALTER TYPE "public"."permission_type" OWNER TO "postgres";

-- ----------------------------
-- Type structure for user_status
-- ----------------------------
DROP TYPE IF EXISTS "public"."user_status";
CREATE TYPE "public"."user_status" AS ENUM (
  'pending',
  'active',
  'suspended',
  'banned'
);
ALTER TYPE "public"."user_status" OWNER TO "postgres";

-- ----------------------------
-- Sequence structure for permissions_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "public"."permissions_id_seq";
CREATE SEQUENCE "public"."permissions_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "public"."permissions_id_seq" OWNER TO "postgres";

-- ----------------------------
-- Sequence structure for roles_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "public"."roles_id_seq";
CREATE SEQUENCE "public"."roles_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "public"."roles_id_seq" OWNER TO "postgres";

-- ----------------------------
-- Sequence structure for token_blacklist_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "public"."token_blacklist_id_seq";
CREATE SEQUENCE "public"."token_blacklist_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "public"."token_blacklist_id_seq" OWNER TO "postgres";

-- ----------------------------
-- Sequence structure for users_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "public"."users_id_seq";
CREATE SEQUENCE "public"."users_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "public"."users_id_seq" OWNER TO "postgres";

-- ----------------------------
-- Table structure for permissions
-- ----------------------------
DROP TABLE IF EXISTS "public"."permissions";
CREATE TABLE "public"."permissions" (
  "id" int4 NOT NULL DEFAULT nextval('permissions_id_seq'::regclass),
  "name" varchar(128) COLLATE "pg_catalog"."default" NOT NULL,
  "display_name" varchar(256) COLLATE "pg_catalog"."default" NOT NULL,
  "description" text COLLATE "pg_catalog"."default",
  "created_at" timestamptz(6) NOT NULL DEFAULT now(),
  "updated_at" timestamptz(6) NOT NULL DEFAULT now(),
  "is_deletable" bool NOT NULL DEFAULT false,
  "is_editable" bool NOT NULL DEFAULT false
)
;
ALTER TABLE "public"."permissions" OWNER TO "postgres";
COMMENT ON COLUMN "public"."permissions"."is_deletable" IS '权限是否可以被删除，默认不可删除';
COMMENT ON COLUMN "public"."permissions"."is_editable" IS '权限是否可以被编辑，默认不可编辑';

-- ----------------------------
-- Records of permissions
-- ----------------------------
BEGIN;
INSERT INTO "public"."permissions" ("id", "name", "display_name", "description", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (2, 'api:user:*', '请求用户接口', '获取用户信息的权限', '2025-11-17 03:25:48.167232+00', '2025-11-19 07:06:37.576849+00', 'f', 'f');
INSERT INTO "public"."permissions" ("id", "name", "display_name", "description", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (1, 'api:*', '请求所有接口', '允许用户请求所有接口', '2025-11-17 02:05:47.496069+00', '2025-11-19 07:06:48.082221+00', 'f', 'f');
INSERT INTO "public"."permissions" ("id", "name", "display_name", "description", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (3, 'api:role:*', '访问角色接口', '允许访问所有角色接口', '2025-11-19 07:07:14.929565+00', '2025-11-19 07:07:14.929565+00', 'f', 'f');
INSERT INTO "public"."permissions" ("id", "name", "display_name", "description", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (4, 'api:permission:*', '访问权限接口', '允许访问所有权限接口', '2025-11-19 07:07:31.94566+00', '2025-11-19 07:07:31.94566+00', 'f', 'f');
COMMIT;

-- ----------------------------
-- Table structure for role_permissions
-- ----------------------------
DROP TABLE IF EXISTS "public"."role_permissions";
CREATE TABLE "public"."role_permissions" (
  "role_id" int4 NOT NULL,
  "permission_id" int4 NOT NULL
)
;
ALTER TABLE "public"."role_permissions" OWNER TO "postgres";

-- ----------------------------
-- Records of role_permissions
-- ----------------------------
BEGIN;
INSERT INTO "public"."role_permissions" ("role_id", "permission_id") VALUES (11, 1);
INSERT INTO "public"."role_permissions" ("role_id", "permission_id") VALUES (12, 2);
INSERT INTO "public"."role_permissions" ("role_id", "permission_id") VALUES (13, 3);
INSERT INTO "public"."role_permissions" ("role_id", "permission_id") VALUES (14, 4);
COMMIT;

-- ----------------------------
-- Table structure for roles
-- ----------------------------
DROP TABLE IF EXISTS "public"."roles";
CREATE TABLE "public"."roles" (
  "id" int4 NOT NULL DEFAULT nextval('roles_id_seq'::regclass),
  "name" varchar(64) COLLATE "pg_catalog"."default" NOT NULL,
  "display_name" varchar(128) COLLATE "pg_catalog"."default" NOT NULL,
  "description" text COLLATE "pg_catalog"."default",
  "is_active" bool NOT NULL DEFAULT true,
  "created_at" timestamptz(6) NOT NULL DEFAULT now(),
  "updated_at" timestamptz(6) NOT NULL DEFAULT now(),
  "is_deletable" bool NOT NULL DEFAULT false,
  "is_editable" bool NOT NULL DEFAULT false
)
;
ALTER TABLE "public"."roles" OWNER TO "postgres";

-- ----------------------------
-- Records of roles
-- ----------------------------
BEGIN;
INSERT INTO "public"."roles" ("id", "name", "display_name", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (11, 'admin', '管理员', '管理员用户，拥有所有的权限。', 't', '2025-11-14 06:43:13.51664+00', '2025-11-14 06:43:13.51664+00', 'f', 'f');
INSERT INTO "public"."roles" ("id", "name", "display_name", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (12, 'user_admin', '用户管理员', '用户管理员', 't', '2025-11-19 07:03:14.294867+00', '2025-11-19 07:03:14.294867+00', 'f', 'f');
INSERT INTO "public"."roles" ("id", "name", "display_name", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (13, 'role_admin', '角色管理员', '角色管理员', 't', '2025-11-19 07:03:29.203128+00', '2025-11-19 07:03:29.203128+00', 'f', 'f');
INSERT INTO "public"."roles" ("id", "name", "display_name", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (14, 'permission_admin', '权限管理员', '权限管理员', 't', '2025-11-19 07:03:44.043309+00', '2025-11-19 07:03:44.043309+00', 'f', 'f');
INSERT INTO "public"."roles" ("id", "name", "display_name", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (10, 'user', '普通用户', '普通用户，只有基本的访问权限。', 't', '2025-11-14 06:43:13.51664+00', '2025-11-14 06:43:13.51664+00', 'f', 'f');
COMMIT;

-- ----------------------------
-- Table structure for token_blacklist
-- ----------------------------
DROP TABLE IF EXISTS "public"."token_blacklist";
CREATE TABLE "public"."token_blacklist" (
  "id" int4 NOT NULL DEFAULT nextval('token_blacklist_id_seq'::regclass),
  "token_hash" varchar(255) COLLATE "pg_catalog"."default" NOT NULL,
  "expires_at" timestamptz(6) NOT NULL,
  "created_at" timestamptz(6) NOT NULL
)
;
ALTER TABLE "public"."token_blacklist" OWNER TO "postgres";

-- ----------------------------
-- Records of token_blacklist
-- ----------------------------
BEGIN;
COMMIT;

-- ----------------------------
-- Table structure for user_roles
-- ----------------------------
DROP TABLE IF EXISTS "public"."user_roles";
CREATE TABLE "public"."user_roles" (
  "user_id" int4 NOT NULL,
  "role_id" int4 NOT NULL
)
;
ALTER TABLE "public"."user_roles" OWNER TO "postgres";

-- ----------------------------
-- Records of user_roles
-- ----------------------------
BEGIN;
INSERT INTO "public"."user_roles" ("user_id", "role_id") VALUES (47, 10);
INSERT INTO "public"."user_roles" ("user_id", "role_id") VALUES (41, 11);
INSERT INTO "public"."user_roles" ("user_id", "role_id") VALUES (43, 12);
INSERT INTO "public"."user_roles" ("user_id", "role_id") VALUES (44, 13);
INSERT INTO "public"."user_roles" ("user_id", "role_id") VALUES (45, 14);
INSERT INTO "public"."user_roles" ("user_id", "role_id") VALUES (46, 12);
INSERT INTO "public"."user_roles" ("user_id", "role_id") VALUES (46, 13);
INSERT INTO "public"."user_roles" ("user_id", "role_id") VALUES (46, 14);
COMMIT;

-- ----------------------------
-- Table structure for users
-- ----------------------------
DROP TABLE IF EXISTS "public"."users";
CREATE TABLE "public"."users" (
  "uuid" uuid NOT NULL DEFAULT gen_random_uuid(),
  "id" int4 NOT NULL DEFAULT nextval('users_id_seq'::regclass),
  "name" varchar(100) COLLATE "pg_catalog"."default" NOT NULL,
  "email" varchar(100) COLLATE "pg_catalog"."default" NOT NULL,
  "password" varchar(100) COLLATE "pg_catalog"."default",
  "description" varchar(128) COLLATE "pg_catalog"."default",
  "is_active" bool NOT NULL DEFAULT true,
  "created_at" timestamptz(6) NOT NULL DEFAULT now(),
  "updated_at" timestamptz(6) NOT NULL DEFAULT now(),
  "is_deletable" bool NOT NULL DEFAULT false,
  "is_editable" bool NOT NULL DEFAULT false
)
;
ALTER TABLE "public"."users" OWNER TO "postgres";

-- ----------------------------
-- Records of users
-- ----------------------------
BEGIN;
INSERT INTO "public"."users" ("id", "name", "email", "password", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (44, '角色管理员', 'role@example.com', '$2b$12$oThXg9Jwt3Ea8LbkHIUKt.H/4npjGDwYg2l5e0eCN8GtRVBaFrGn2', NULL, 't', '2025-11-26 01:05:46.794926+00', '2025-11-26 01:05:46.794926+00', 'f', 'f');
INSERT INTO "public"."users" ("id", "name", "email", "password", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (45, '权限管理员', 'permission@example.com', '$2b$12$aOojd8b7Lpz0tWFoWpb7wec6YYdlmDfSwMePmGVjDbYVEDBBxdGaG', NULL, 't', '2025-11-26 01:06:03.44389+00', '2025-11-26 01:06:03.44389+00', 'f', 'f');
INSERT INTO "public"."users" ("id", "name", "email", "password", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (46, 'rbac管理员', 'rbac@example.com', '$2b$12$xgRUPf/UN0yuqBSTXE6dQuYpTB8ALG9vODzwYluLZNBa17mlkhzFG', NULL, 't', '2025-11-26 01:06:16.975121+00', '2025-11-26 01:06:16.975121+00', 'f', 'f');
INSERT INTO "public"."users" ("id", "name", "email", "password", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (43, '用户管理员', 'user@example.com', '$2b$12$P3ZFrwEgliY9jvsv82LjC./VF4yFAAM04kAKdzyJGVVn8mSpwhk2u', NULL, 't', '2025-11-25 09:30:29.643522+00', '2025-11-25 09:30:29.643522+00', 'f', 'f');
INSERT INTO "public"."users" ("id", "name", "email", "password", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (47, '普通用户', 'normal@example.com', '$2b$12$bq3DGj26kC4W5vsDDZ5qLOszTGfVSZzNL019ujq2cUYxxoJ1FufXG', NULL, 't', '2025-11-26 01:08:40.491969+00', '2025-11-26 01:08:40.491969+00', 'f', 'f');
INSERT INTO "public"."users" ("id", "name", "email", "password", "description", "is_active", "created_at", "updated_at", "is_deletable", "is_editable") VALUES (41, '管理员', 'admin@example.com', '$2b$12$FTri.LHs.2oC.PxrUwZ7z.QfQjfhv/kYPtnMsZf/ouqo25b7GWbXi', '是管理员', 't', '2025-11-14 06:43:13.51664+00', '2025-11-25 07:18:33.115819+00', 'f', 'f');
COMMIT;

-- ----------------------------
-- Function structure for trigger_set_updated_at
-- ----------------------------
DROP FUNCTION IF EXISTS "public"."trigger_set_updated_at"();
CREATE FUNCTION "public"."trigger_set_updated_at"()
  RETURNS "pg_catalog"."trigger" AS $BODY$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$BODY$
  LANGUAGE plpgsql VOLATILE
  COST 100;
ALTER FUNCTION "public"."trigger_set_updated_at"() OWNER TO "postgres";

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "public"."permissions_id_seq"
OWNED BY "public"."permissions"."id";
SELECT setval('"public"."permissions_id_seq"', 4, true);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "public"."roles_id_seq"
OWNED BY "public"."roles"."id";
SELECT setval('"public"."roles_id_seq"', 15, true);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "public"."token_blacklist_id_seq"
OWNED BY "public"."token_blacklist"."id";
SELECT setval('"public"."token_blacklist_id_seq"', 32, true);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "public"."users_id_seq"
OWNED BY "public"."users"."id";
SELECT setval('"public"."users_id_seq"', 47, true);

-- ----------------------------
-- Indexes structure for table permissions
-- ----------------------------
CREATE UNIQUE INDEX "idx_permissions_name" ON "public"."permissions" USING btree (
  "name" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);

-- ----------------------------
-- Triggers structure for table permissions
-- ----------------------------
CREATE TRIGGER "set_updated_at_on_permissions" BEFORE UPDATE ON "public"."permissions"
FOR EACH ROW
EXECUTE PROCEDURE "public"."trigger_set_updated_at"();

-- ----------------------------
-- Uniques structure for table permissions
-- ----------------------------
ALTER TABLE "public"."permissions" ADD CONSTRAINT "permissions_name_key" UNIQUE ("name");

-- ----------------------------
-- Primary Key structure for table permissions
-- ----------------------------
ALTER TABLE "public"."permissions" ADD CONSTRAINT "permissions_pkey" PRIMARY KEY ("id");

-- ----------------------------
-- Indexes structure for table role_permissions
-- ----------------------------
CREATE INDEX "idx_role_permissions_permission_id" ON "public"."role_permissions" USING btree (
  "permission_id" "pg_catalog"."int4_ops" ASC NULLS LAST
);
CREATE INDEX "idx_role_permissions_role_id" ON "public"."role_permissions" USING btree (
  "role_id" "pg_catalog"."int4_ops" ASC NULLS LAST
);

-- ----------------------------
-- Primary Key structure for table role_permissions
-- ----------------------------
ALTER TABLE "public"."role_permissions" ADD CONSTRAINT "role_permissions_pkey" PRIMARY KEY ("role_id", "permission_id");

-- ----------------------------
-- Indexes structure for table roles
-- ----------------------------
CREATE INDEX "idx_roles_display_name" ON "public"."roles" USING btree (
  "display_name" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);
CREATE INDEX "idx_roles_is_active" ON "public"."roles" USING btree (
  "is_active" "pg_catalog"."bool_ops" ASC NULLS LAST
);
CREATE INDEX "idx_roles_name" ON "public"."roles" USING btree (
  "name" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);

-- ----------------------------
-- Uniques structure for table roles
-- ----------------------------
ALTER TABLE "public"."roles" ADD CONSTRAINT "roles_name_key" UNIQUE ("name");

-- ----------------------------
-- Primary Key structure for table roles
-- ----------------------------
ALTER TABLE "public"."roles" ADD CONSTRAINT "roles_pkey" PRIMARY KEY ("id");

-- ----------------------------
-- Indexes structure for table token_blacklist
-- ----------------------------
CREATE INDEX "ix_token_blacklist_expires_at" ON "public"."token_blacklist" USING btree (
  "expires_at" "pg_catalog"."timestamptz_ops" ASC NULLS LAST
);
CREATE INDEX "ix_token_blacklist_id" ON "public"."token_blacklist" USING btree (
  "id" "pg_catalog"."int4_ops" ASC NULLS LAST
);
CREATE UNIQUE INDEX "ix_token_blacklist_token_hash" ON "public"."token_blacklist" USING btree (
  "token_hash" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);

-- ----------------------------
-- Primary Key structure for table token_blacklist
-- ----------------------------
ALTER TABLE "public"."token_blacklist" ADD CONSTRAINT "token_blacklist_pkey" PRIMARY KEY ("id");

-- ----------------------------
-- Indexes structure for table user_roles
-- ----------------------------
CREATE INDEX "idx_user_roles_role_id_copy1" ON "public"."user_roles" USING btree (
  "role_id" "pg_catalog"."int4_ops" ASC NULLS LAST
);
CREATE INDEX "idx_user_roles_user_id_copy1" ON "public"."user_roles" USING btree (
  "user_id" "pg_catalog"."int4_ops" ASC NULLS LAST
);

-- ----------------------------
-- Primary Key structure for table user_roles
-- ----------------------------
ALTER TABLE "public"."user_roles" ADD CONSTRAINT "user_roles_copy1_pkey" PRIMARY KEY ("user_id", "role_id");

-- ----------------------------
-- Indexes structure for table users
-- ----------------------------
CREATE INDEX "ix_users_created_at" ON "public"."users" USING btree (
  "created_at" "pg_catalog"."timestamptz_ops" ASC NULLS LAST
);
CREATE INDEX "ix_users_description" ON "public"."users" USING btree (
  "description" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);
CREATE UNIQUE INDEX "ix_users_email" ON "public"."users" USING btree (
  "email" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);
CREATE INDEX "ix_users_id" ON "public"."users" USING btree (
  "id" "pg_catalog"."int4_ops" ASC NULLS LAST
);
CREATE INDEX "ix_users_is_active" ON "public"."users" USING btree (
  "is_active" "pg_catalog"."bool_ops" ASC NULLS LAST
);
CREATE INDEX "ix_users_name" ON "public"."users" USING btree (
  "name" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);
CREATE INDEX "ix_users_updated_at" ON "public"."users" USING btree (
  "updated_at" "pg_catalog"."timestamptz_ops" ASC NULLS LAST
);

-- ----------------------------
-- Primary Key structure for table users
-- ----------------------------
ALTER TABLE "public"."users" ADD CONSTRAINT "users_pkey" PRIMARY KEY ("id");

-- ----------------------------
-- Foreign Keys structure for table role_permissions
-- ----------------------------
ALTER TABLE "public"."role_permissions" ADD CONSTRAINT "role_permissions_permission_id_fkey" FOREIGN KEY ("permission_id") REFERENCES "public"."permissions" ("id") ON DELETE RESTRICT ON UPDATE NO ACTION;
ALTER TABLE "public"."role_permissions" ADD CONSTRAINT "role_permissions_role_id_fkey" FOREIGN KEY ("role_id") REFERENCES "public"."roles" ("id") ON DELETE CASCADE ON UPDATE NO ACTION;

-- ----------------------------
-- Foreign Keys structure for table user_roles
-- ----------------------------
ALTER TABLE "public"."user_roles" ADD CONSTRAINT "user_roles_copy1_role_id_fkey" FOREIGN KEY ("role_id") REFERENCES "public"."roles" ("id") ON DELETE RESTRICT ON UPDATE NO ACTION;
ALTER TABLE "public"."user_roles" ADD CONSTRAINT "user_roles_copy1_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "public"."users" ("id") ON DELETE CASCADE ON UPDATE NO ACTION;


-- 初始化权限目录、授权操作及审计表。
BEGIN;
SELECT setval('public.permissions_id_seq', GREATEST((SELECT COALESCE(MAX(id), 0) FROM public.permissions), 1));
SELECT setval('public.roles_id_seq', GREATEST((SELECT COALESCE(MAX(id), 0) FROM public.roles), 1));
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:*', '全局管理（含授权）', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:permission:*', '权限：资料维护（不含授权）', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:permission:create', '权限：新增', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:permission:delete', '权限：删除', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:permission:read', '权限：查询', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:permission:update', '权限：编辑', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:role:*', '角色：资料维护（不含授权）', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:role:assign-permission', '角色：设置权限', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:role:create', '角色：新增', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:role:delete', '角色：删除', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:role:read', '角色：查询', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:role:update', '角色：编辑', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:user:*', '用户：资料维护（不含授权）', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:user:assign-role', '用户：分配角色', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:user:create', '用户：新增', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:user:delete', '用户：删除', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:user:read', '用户：查询', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('api:user:update', '用户：编辑', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('menu:*', '全部菜单', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('menu:chart', '图表菜单', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('menu:dashboard', '工作台菜单', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('menu:permission', '权限管理菜单', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('menu:role', '角色管理菜单', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('menu:setting', '设置菜单', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, is_editable, is_deletable) VALUES ('menu:user', '用户管理菜单', false, false) ON CONFLICT (name) DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'admin' AND p.name = 'api:*' ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'admin' AND p.name = 'menu:*' ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'user' AND p.name = 'menu:dashboard' ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'user' AND p.name = 'menu:setting' ON CONFLICT DO NOTHING;
-- 用户管理员显式关联全部用户接口权限及用户管理菜单。
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'user_admin' AND (p.name LIKE 'api:user:%' OR p.name = 'menu:user') ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'user_admin' AND p.name = 'menu:dashboard' ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'user_admin' AND p.name = 'menu:setting' ON CONFLICT DO NOTHING;
-- 角色管理员显式关联全部角色接口权限、角色管理菜单及用户角色分配能力。
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p
WHERE r.name = 'role_admin'
  AND (p.name LIKE 'api:role:%' OR p.name IN ('menu:role', 'api:user:assign-role'))
ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'role_admin' AND p.name = 'menu:dashboard' ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'role_admin' AND p.name = 'menu:setting' ON CONFLICT DO NOTHING;
-- 权限管理员拥有完整的权限目录能力，并可查看引用角色及在自身范围内设置角色权限。
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p
WHERE r.name = 'permission_admin' AND p.name IN (
    'api:permission:*',
    'api:permission:read', 'api:permission:create',
    'api:permission:update', 'api:permission:delete',
    'api:role:read', 'api:role:assign-permission',
    'menu:permission'
)
ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'permission_admin' AND p.name = 'menu:dashboard' ON CONFLICT DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id) SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p WHERE r.name = 'permission_admin' AND p.name = 'menu:setting' ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS public.authorization_audits (
    id SERIAL PRIMARY KEY,
    actor_id INTEGER,
    target_type VARCHAR(32) NOT NULL,
    target_id INTEGER NOT NULL,
    action VARCHAR(64) NOT NULL,
    before JSON NOT NULL,
    after JSON NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_authorization_audits_actor_id ON public.authorization_audits (actor_id);
CREATE INDEX IF NOT EXISTS ix_authorization_audits_target_id ON public.authorization_audits (target_id);
COMMIT;

-- 用户鉴权 UUID 永久保留，不允许修改或复用。
BEGIN;
CREATE TABLE IF NOT EXISTS "public"."user_identities" (
  "uuid" uuid PRIMARY KEY,
  "created_at" timestamptz NOT NULL DEFAULT now()
);
INSERT INTO "public"."user_identities" (uuid)
SELECT uuid FROM "public"."users" ON CONFLICT (uuid) DO NOTHING;
CREATE UNIQUE INDEX IF NOT EXISTS "ix_users_uuid" ON "public"."users" (uuid);

DO $guards$
BEGIN
    CREATE OR REPLACE FUNCTION public.guard_user_uuid()
    RETURNS trigger LANGUAGE plpgsql AS $function$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            NEW.uuid := COALESCE(NEW.uuid, gen_random_uuid());
            INSERT INTO public.user_identities (uuid) VALUES (NEW.uuid);
        ELSIF NEW.uuid IS DISTINCT FROM OLD.uuid THEN
            RAISE EXCEPTION 'User UUID is immutable' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END;
    $function$;

    CREATE OR REPLACE FUNCTION public.guard_user_identity_history()
    RETURNS trigger LANGUAGE plpgsql AS $function$
    BEGIN
        RAISE EXCEPTION 'User identity history is append-only' USING ERRCODE = '23514';
    END;
    $function$;

    DROP TRIGGER IF EXISTS users_uuid_guard ON public.users;
    CREATE TRIGGER users_uuid_guard
        BEFORE INSERT OR UPDATE OF uuid ON public.users
        FOR EACH ROW EXECUTE FUNCTION public.guard_user_uuid();

    DROP TRIGGER IF EXISTS user_identities_history_guard ON public.user_identities;
    CREATE TRIGGER user_identities_history_guard
        BEFORE UPDATE OR DELETE ON public.user_identities
        FOR EACH ROW EXECUTE FUNCTION public.guard_user_identity_history();

    DROP TRIGGER IF EXISTS user_identities_truncate_guard ON public.user_identities;
    CREATE TRIGGER user_identities_truncate_guard
        BEFORE TRUNCATE ON public.user_identities
        FOR EACH STATEMENT EXECUTE FUNCTION public.guard_user_identity_history();
END;
$guards$;
COMMIT;

-- 登录会话：初始化会话及密码变更、停用账号时的会话撤销约束。
BEGIN;
CREATE TABLE IF NOT EXISTS auth_sessions (
    id UUID PRIMARY KEY,
    user_uuid UUID NOT NULL REFERENCES users(uuid) ON DELETE CASCADE,
    refresh_jti UUID NOT NULL UNIQUE,
    persistent BOOLEAN NOT NULL DEFAULT false,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_auth_sessions_user_uuid ON auth_sessions(user_uuid);
CREATE INDEX IF NOT EXISTS ix_auth_sessions_expires_at ON auth_sessions(expires_at);

CREATE OR REPLACE FUNCTION "public".revoke_changed_user_sessions()
RETURNS trigger LANGUAGE plpgsql AS $session_guard$
BEGIN
    IF NEW.password IS DISTINCT FROM OLD.password
       OR (OLD.is_active AND NOT NEW.is_active) THEN
        UPDATE "public".auth_sessions
        SET revoked_at = CURRENT_TIMESTAMP
        WHERE user_uuid = OLD.uuid AND revoked_at IS NULL;
    END IF;
    RETURN NEW;
END;
$session_guard$;
DROP TRIGGER IF EXISTS users_revoke_sessions ON "public".users;
CREATE TRIGGER users_revoke_sessions
AFTER UPDATE OF password, is_active ON "public".users
FOR EACH ROW EXECUTE FUNCTION "public".revoke_changed_user_sessions();

COMMIT;


-- AI 对话权限与独立角色。
-- 随空库初始化创建，不自动给用户分配角色。
BEGIN;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:chat:use', 'AI 对话：使用', '调用 DeepSeek 流式对话接口', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('menu:chat', 'AI 对话菜单', '菜单可见性由 api:chat:use 推导', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.roles (name, display_name, description, is_active, is_editable, is_deletable)
VALUES ('ai_user', 'AI 对话用户', '允许使用大模型流式对话', true, true, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p
WHERE r.name = 'ai_user' AND p.name IN ('api:chat:use', 'menu:chat')
ON CONFLICT DO NOTHING;
COMMIT;


-- ----------------------------
-- 部门树：数据权限基座。
-- upload_sessions / upload_files / role_dept_scopes / users.dept_id 等通过外键引用，
-- 必须先于所有引用它的表创建。幂等可重复执行
-- ----------------------------
BEGIN;
CREATE TABLE IF NOT EXISTS departments (
    id           BIGSERIAL PRIMARY KEY,
    name         VARCHAR(100) NOT NULL,
    parent_id    BIGINT REFERENCES departments(id) ON DELETE SET NULL,
    -- 物化路径形如 /1/5/12/（含自身 id，恒以 / 结尾），"部门及以下"用前缀匹配
    path         VARCHAR(500) NOT NULL DEFAULT '/',
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,
    is_editable  BOOLEAN NOT NULL DEFAULT TRUE,
    is_deletable BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_departments_path ON departments (path);
CREATE INDEX IF NOT EXISTS ix_departments_name ON departments (name);
CREATE INDEX IF NOT EXISTS ix_departments_parent_id ON departments (parent_id);
COMMIT;


-- ----------------------------
-- 断点续传 + 秒传（数据权限隔离版）
-- upload_sessions：上传会话，PK (file_hash, owner_user_uuid) 按用户隔离；
--                  创建时快照归属（调岗不追溯）。协议状态，不纳入行级过滤
-- upload_chunks：已收分片，复合外键跟随会话
-- upload_files：秒传索引，PK (file_hash, owner_user_uuid)，继承 DataScopedPkMixin
--               纳入全局行级过滤——秒传命中与下载按数据范围裁剪
-- 详见 docs/数据权限设计方案.md §7 阶段三
-- ----------------------------
BEGIN;
CREATE TABLE IF NOT EXISTS upload_sessions (
    file_hash       VARCHAR(32) NOT NULL,
    owner_user_uuid UUID NOT NULL REFERENCES users(uuid) ON DELETE CASCADE,
    dept_id         BIGINT REFERENCES departments(id) ON DELETE SET NULL,
    file_name       VARCHAR(512) NOT NULL,
    file_size       BIGINT NOT NULL,
    chunk_size      INTEGER NOT NULL,
    chunk_count     INTEGER NOT NULL,
    total_hash      VARCHAR(32) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    merged          BOOLEAN NOT NULL DEFAULT FALSE,
    merged_path     VARCHAR(1024),
    last_error      VARCHAR(256),
    PRIMARY KEY (file_hash, owner_user_uuid)
);
CREATE INDEX IF NOT EXISTS ix_upload_sessions_dept_id ON upload_sessions (dept_id);

CREATE TABLE IF NOT EXISTS upload_chunks (
    file_hash       VARCHAR(32) NOT NULL,
    owner_user_uuid UUID NOT NULL,
    chunk_index     INTEGER NOT NULL,
    chunk_hash      VARCHAR(32) NOT NULL,
    uploaded_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (file_hash, owner_user_uuid, chunk_index),
    FOREIGN KEY (file_hash, owner_user_uuid)
        REFERENCES upload_sessions(file_hash, owner_user_uuid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS upload_files (
    file_hash       VARCHAR(32) NOT NULL,
    owner_user_uuid UUID NOT NULL REFERENCES users(uuid) ON DELETE RESTRICT,
    dept_id         BIGINT REFERENCES departments(id) ON DELETE RESTRICT,
    path            VARCHAR(1024) NOT NULL,
    file_name       VARCHAR(512) NOT NULL,
    size            BIGINT NOT NULL,
    merged_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (file_hash, owner_user_uuid)
);
CREATE INDEX IF NOT EXISTS ix_upload_files_dept_id ON upload_files (dept_id);
COMMIT;


-- 断点续传菜单与上传接口权限、独立角色。
-- admin 角色通过 menu:* / api:* 通配自动覆盖。
BEGIN;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:upload:use', '断点续传：使用', '调用断点续传上传接口（init/check/chunk/merge/download）', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('menu:upload', '断点续传菜单', '断点续传演示页菜单可见性', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.roles (name, display_name, description, is_active, is_editable, is_deletable)
VALUES ('upload_user', '断点续传用户', '允许使用断点续传上传功能', true, true, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p
WHERE r.name = 'upload_user' AND p.name IN ('api:upload:use', 'menu:upload')
ON CONFLICT DO NOTHING;
COMMIT;


-- ----------------------------
-- 系统通知（公告）：管理员创建，publish_at 到期由调度任务全员 WS 广播
-- id 与推送载荷 NotificationPayload.id 同源，前端弹窗按钮据此跳详情页
-- ----------------------------
BEGIN;
CREATE TABLE IF NOT EXISTS notices (
    id              UUID PRIMARY KEY,
    title           VARCHAR(100) NOT NULL,
    content         TEXT NOT NULL,
    level           VARCHAR(16) NOT NULL DEFAULT 'info',
    publish_at      TIMESTAMPTZ NOT NULL,
    status          VARCHAR(16) NOT NULL DEFAULT 'pending',
    published_at    TIMESTAMPTZ,
    created_by_uuid UUID REFERENCES users(uuid) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_notices_publish_at ON notices (publish_at);
CREATE INDEX IF NOT EXISTS ix_notices_status ON notices (status);
COMMIT;

-- 通知发布权限：admin 角色通过 api:* 通配自动覆盖；
-- 列表/详情对所有登录用户开放（普通用户仅见已发布），无需授权。
BEGIN;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:notifications:*', '通知发布管理', '创建、撤销系统发布通知（api:notifications:create / delete）', false, false)
ON CONFLICT (name) DO NOTHING;
COMMIT;


-- ----------------------------
-- 数据权限（Data Scope）：角色数据范围。部门树已在上方创建
-- 详见 docs/数据权限设计方案.md；幂等可重复执行
-- ----------------------------
BEGIN;
-- CUSTOM 档角色的授权部门集合
CREATE TABLE IF NOT EXISTS role_dept_scopes (
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    dept_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, dept_id)
);
COMMIT;

-- roles.data_scope：数据范围档位（默认 SELF 最小权限）；users.dept_id：归属部门
BEGIN;
ALTER TABLE roles ADD COLUMN IF NOT EXISTS data_scope VARCHAR(20) NOT NULL DEFAULT 'SELF';
ALTER TABLE users ADD COLUMN IF NOT EXISTS dept_id BIGINT REFERENCES departments(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_users_dept_id ON users (dept_id);
COMMIT;

-- 种子数据：根部门 + 部门管理权限/菜单 + 角色授权操作
BEGIN;
INSERT INTO public.departments (id, name, parent_id, path)
VALUES (1, '总部', NULL, '/1/')
ON CONFLICT (id) DO NOTHING;
SELECT setval('public.departments_id_seq', GREATEST((SELECT COALESCE(MAX(id), 0) FROM public.departments), 1));

INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:department:*', '部门：资料维护', '部门树管理（api:department:read / create / update / delete）', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:department:create', '部门：新增', '创建部门节点', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:department:delete', '部门：删除', '删除部门节点', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:department:read', '部门：查询', '查询部门树', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:department:update', '部门：编辑', '更新/移动部门节点', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:role:assign-scope', '角色：设置数据范围', '调整角色数据范围档位与 CUSTOM 授权部门', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('menu:department', '部门管理菜单', '部门管理页菜单可见性', false, false)
ON CONFLICT (name) DO NOTHING;

-- admin 通过 api:* 通配自动覆盖新增权限；这里只补数据范围基线：
-- admin 角色必须 ALL（否则全局管理员将看不到任何业务数据）
UPDATE public.roles SET data_scope = 'ALL' WHERE name = 'admin';
-- 角色管理员补授权：设置角色数据范围 + 部门查询（CUSTOM 部门多选回显）
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p
WHERE r.name = 'role_admin' AND p.name IN ('api:role:assign-scope', 'api:department:read', 'menu:department')
ON CONFLICT DO NOTHING;
COMMIT;

-- ----------------------------
-- 阶段二：订单表（第一个 DataScoped 业务资源）
-- 详见 docs/数据权限设计方案.md §3.4；幂等可重复执行
-- ----------------------------
BEGIN;
CREATE TABLE IF NOT EXISTS orders (
    id               BIGSERIAL PRIMARY KEY,
    -- 数据权限归属字段（创建时快照固化，调岗不追溯）
    owner_user_uuid  UUID NOT NULL REFERENCES users(uuid) ON DELETE RESTRICT,
    dept_id          BIGINT NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
    -- 业务字段
    title            VARCHAR(200) NOT NULL,
    amount           NUMERIC(14, 2) NOT NULL DEFAULT 0,
    status           VARCHAR(20) NOT NULL DEFAULT 'pending',
    remark           TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_orders_owner_user_uuid ON orders (owner_user_uuid);
CREATE INDEX IF NOT EXISTS ix_orders_dept_id ON orders (dept_id);
CREATE INDEX IF NOT EXISTS ix_orders_status ON orders (status);
COMMIT;

-- 种子数据：订单权限 + 菜单
BEGIN;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:order:read', '订单：查询', '查询数据范围内可见的订单列表与详情', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:order:create', '订单：新增', '创建订单（归属部门取创建人快照）', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:order:update', '订单：编辑', '更新范围内可见订单的业务字段', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:order:delete', '订单：删除', '删除范围内可见的订单', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('menu:order', '订单菜单', '订单管理页菜单可见性', false, false)
ON CONFLICT (name) DO NOTHING;

-- 角色管理员补授权：订单查询 + 菜单（与部门基线一致，便于配置范围时自检）
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p
WHERE r.name = 'role_admin' AND p.name IN ('api:order:read', 'menu:order')
ON CONFLICT DO NOTHING;
COMMIT;


-- ----------------------------
-- 迁移：upload 表结构升级为按用户隔离（数据权限阶段三）
-- 仅对仍为旧结构（file_hash 单列主键）且表内无数据的环境生效；
-- 旧表有数据时跳过并给出提示（需人工处理后再手动执行）。
-- ----------------------------
DO $$
DECLARE
    has_table BOOLEAN;
    is_old_layout BOOLEAN;
    has_rows BOOLEAN;
BEGIN
    SELECT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_name = 'upload_sessions'
          AND table_schema = current_schema()
    ) INTO has_table;

    IF has_table THEN
        SELECT EXISTS (
            SELECT 1 FROM information_schema.table_constraints
            WHERE table_name = 'upload_sessions'
              AND table_schema = current_schema()
              AND constraint_type = 'PRIMARY KEY'
        ) AND NOT EXISTS (
            SELECT 1
            FROM information_schema.key_column_usage k
            JOIN information_schema.table_constraints tc
              ON tc.constraint_name = k.constraint_name
             AND tc.constraint_schema = k.constraint_schema
            WHERE k.table_name = 'upload_sessions'
              AND k.table_schema = current_schema()
              AND tc.constraint_type = 'PRIMARY KEY'
              AND k.column_name = 'owner_user_uuid'
        ) INTO is_old_layout;

        IF NOT is_old_layout THEN
            RAISE NOTICE 'upload 表已是新结构，跳过迁移';
            RETURN;
        END IF;

        SELECT EXISTS (SELECT 1 FROM upload_sessions)
            OR EXISTS (SELECT 1 FROM upload_files) INTO has_rows;
        IF has_rows THEN
            RAISE NOTICE 'upload 表存在数据，跳过迁移：请先归档/清理数据后手动重建（新结构见上方建表语句）';
            RETURN;
        END IF;

        DROP TABLE IF EXISTS upload_chunks CASCADE;
        DROP TABLE IF EXISTS upload_files CASCADE;
        DROP TABLE IF EXISTS upload_sessions CASCADE;
    END IF;
    -- 表不存在（全新环境或已清理）时同样走重建

    CREATE TABLE upload_sessions (
        file_hash       VARCHAR(32) NOT NULL,
        owner_user_uuid UUID NOT NULL REFERENCES users(uuid) ON DELETE CASCADE,
        dept_id         BIGINT REFERENCES departments(id) ON DELETE SET NULL,
        file_name       VARCHAR(512) NOT NULL,
        file_size       BIGINT NOT NULL,
        chunk_size      INTEGER NOT NULL,
        chunk_count     INTEGER NOT NULL,
        total_hash      VARCHAR(32) NOT NULL,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        merged          BOOLEAN NOT NULL DEFAULT FALSE,
        merged_path     VARCHAR(1024),
        last_error      VARCHAR(256),
        PRIMARY KEY (file_hash, owner_user_uuid)
    );
    CREATE INDEX ix_upload_sessions_dept_id ON upload_sessions (dept_id);

    CREATE TABLE upload_chunks (
        file_hash       VARCHAR(32) NOT NULL,
        owner_user_uuid UUID NOT NULL,
        chunk_index     INTEGER NOT NULL,
        chunk_hash      VARCHAR(32) NOT NULL,
        uploaded_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (file_hash, owner_user_uuid, chunk_index),
        FOREIGN KEY (file_hash, owner_user_uuid)
            REFERENCES upload_sessions(file_hash, owner_user_uuid) ON DELETE CASCADE
    );

    CREATE TABLE upload_files (
        file_hash       VARCHAR(32) NOT NULL,
        owner_user_uuid UUID NOT NULL REFERENCES users(uuid) ON DELETE RESTRICT,
        dept_id         BIGINT REFERENCES departments(id) ON DELETE RESTRICT,
        path            VARCHAR(1024) NOT NULL,
        file_name       VARCHAR(512) NOT NULL,
        size            BIGINT NOT NULL,
        merged_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (file_hash, owner_user_uuid)
    );
    CREATE INDEX ix_upload_files_dept_id ON upload_files (dept_id);
    RAISE NOTICE 'upload 表已按用户隔离结构就绪';
END $$;

-- 无部门用户兜底归属总部（幂等：仅修正 dept_id 为空的行，总部部门不存在时跳过）
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.departments WHERE id = 1) THEN
        UPDATE public.users
        SET dept_id = 1, updated_at = CURRENT_TIMESTAMP
        WHERE dept_id IS NULL;
        RAISE NOTICE '无部门用户已兜底归属总部(id=1)';
    END IF;
END $$;

-- 用户部门调整权限（api:* 通配自动覆盖管理员；用户管理员显式补授）
INSERT INTO public.permissions (name, display_name, description, is_editable, is_deletable)
VALUES ('api:user:update-dept', '用户：调整部门', '调整用户归属部门', false, false)
ON CONFLICT (name) DO NOTHING;
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM public.roles r CROSS JOIN public.permissions p
WHERE r.name IN ('admin', 'user_admin') AND p.name = 'api:user:update-dept'
ON CONFLICT DO NOTHING;
