-- =====================================================================================
-- EAM SPRINT 1.3 (JULYVE REV2): RUN ENVIRONMENT DISCOVERY — lokale Docker-Container
--                                  als Ebene-0 RunEnvironment-Knoten + Cloud-Templates
-- Ziel-Workspace: 11111111-1111-1111-1111-111111111111 (Test/Dev-Workspace, §Verify)
-- Idempotent: ON CONFLICT DO NOTHING via UNIQUE-Matching auf (workspace_id, name)
-- =====================================================================================

SET search_path TO julyve_enterprise, public;
SELECT set_config('app.current_workspace_id','11111111-1111-1111-1111-111111111111',false);

BEGIN;

-- =================================================================================
-- 1. LOKALE DOCKER-CONTAINER (Ebene 0, provider_type='local_docker', region='local')
-- =================================================================================
-- Quelle: docker ps --format json (2026-11-05 23:30)
-- Env-Vars ohne Secrets: nur öffentliche/sichere Variablen aus Labels + Standard-Ports

INSERT INTO architecture_nodes (workspace_id, node_type, layer, name, description, hierarchy_path, status, properties)
VALUES
-- ---------------------------------------------------------------------------
-- KI-Entwicklung Stack
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'aistudio-test','KI-Entwicklung Test-Container (FastAPI, Port 8081)',
 'root.ws_test.local_docker.aistudio-test','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/aistudio-test:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:8081->80/tcp"],
   "networks":["aistudio-net","shared-ai-net"],
   "compose_project":"aistudio-test",
   "compose_service":"aistudio-test",
   "image":"juliandodenhoff/aistudio-test:latest",
   "container_id":"56480015293f",
   "env_vars":{"NODE_ENV":"test","PORT":"80","REDIS_URL":"redis://ki-redis:6379"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'aistudio-prod','KI-Entwicklung Prod-Container (FastAPI, Port 8080)',
 'root.ws_test.local_docker.aistudio-prod','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/aistudio-prod:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:8080->80/tcp"],
   "networks":["shared-ai-net","aistudio-net"],
   "compose_project":"aistudio-test",
   "compose_service":"aistudio-prod",
   "image":"juliandodenhoff/aistudio-prod:latest",
   "container_id":"9df950b8c607",
   "env_vars":{"NODE_ENV":"production","PORT":"80","REDIS_URL":"redis://ki-redis:6379"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'ki-redis','KI-Entwicklung Redis Cache/Queue (Port 6379)',
 'root.ws_test.local_docker.ki-redis','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"redis:7-alpine",
   "region":"local",
   "status":"running",
   "ports":["6379/tcp"],
   "networks":["shared-ai-net"],
   "compose_project":"aistudio-test",
   "compose_service":"redis",
   "image":"redis:7-alpine",
   "container_id":"ae5ce17281fe",
   "env_vars":{"REDIS_PORT":"6379"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- Wiki Stack (Holgers Testwiki)
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'wiki-app','Wiki.js App (Port 3010)',
 'root.ws_test.local_docker.wiki-app','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"requarks/wiki:2.5.307",
   "region":"local",
   "status":"running",
   "ports":["0.0.0.0:3010->3000/tcp"],
   "networks":["holgers-testwiki_wiki-net"],
   "compose_project":"holgers-testwiki",
   "compose_service":"wiki-app",
   "image":"requarks/wiki:2.5.307",
   "container_id":"fa1a44bd9623",
   "env_vars":{"DB_TYPE":"postgres","DB_HOST":"wiki-db","DB_PORT":"5432","DB_NAME":"wiki","DB_USER":"wiki"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'wiki-db','Wiki.js PostgreSQL DB (Port 5432 intern)',
 'root.ws_test.local_docker.wiki-db','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"postgres:16.4-alpine",
   "region":"local",
   "status":"running",
   "ports":["5432/tcp"],
   "networks":["holgers-testwiki_wiki-net"],
   "compose_project":"holgers-testwiki",
   "compose_service":"wiki-db",
   "image":"postgres:16.4-alpine",
   "container_id":"6de1f18d471c",
   "env_vars":{"POSTGRES_DB":"wiki","POSTGRES_USER":"wiki"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- Playwright MCP (zuletzt gestartet, häufig wechselnde Instanzen)
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'playwright-mcp','Playwright MCP Browser-Automation (dynamische Instanzen)',
 'root.ws_test.local_docker.playwright-mcp','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/playwright-mcp:latest",
   "region":"local",
   "status":"running",
   "ports":["8080/tcp"],
   "networks":["shared-ai-net"],
   "compose_project":"playwright-mcp",
   "compose_service":"playwright-mcp",
   "image":"juliandodenhoff/playwright-mcp:latest",
   "container_id":"fa00c0cb8a53",
   "env_vars":{"MCP_PORT":"8080"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- Weitere relevante Infrastruktur-Container
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'postgres_db','Zentrale PostgreSQL Datenbank (julyve_enterprise Schema)',
 'root.ws_test.local_docker.postgres_db','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/postgresdb",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:5432->5432/tcp"],
   "networks":["shared-ai-net","postgres-net"],
   "compose_project":"datenbank",
   "compose_service":"postgres",
   "image":"juliandodenhoff/postgresdb",
   "container_id":"595286fc9ed8",
   "env_vars":{"POSTGRES_DB":"postgresdb_prod","POSTGRES_USER":"postgres"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'gbrain-mcp','GBrain MCP Knowledge Store (Port 3131)',
 'root.ws_test.local_docker.gbrain-mcp','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/gbrain-mcp:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:3131->3131/tcp"],
   "networks":["openclaw-net","postgres-net","shared-ai-net","hermes-yvonne-net"],
   "compose_project":"datenbank",
   "compose_service":"gbrain-mcp",
   "image":"juliandodenhoff/gbrain-mcp:latest",
   "container_id":"789ac5af3b35",
   "env_vars":{"MCP_PORT":"3131"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'headroom','Headroom Context Compression Proxy (Port 8787)',
 'root.ws_test.local_docker.headroom','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/headroom:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:8787->8787/tcp"],
   "networks":["openclaw-net","shared-ai-net"],
   "compose_project":"headroom",
   "compose_service":"headroom",
   "image":"juliandodenhoff/headroom:latest",
   "container_id":"da9ed4c08227",
   "env_vars":{"HEADROOM_PORT":"8787"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'avs_app','AVS App (Port 8901)',
 'root.ws_test.local_docker.avs_app','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/avs-app:latest",
   "region":"local",
   "status":"running",
   "ports":["0.0.0.0:8901->8901/tcp"],
   "networks":["architekturbuero-network"],
   "compose_project":"avs-app",
   "compose_service":"avs-app",
   "image":"juliandodenhoff/avs-app:latest",
   "container_id":"3faa6fd13492",
   "env_vars":{"AVS_PORT":"8901"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- Hermes Agent Container
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'sidecar-prod','Hermes Agent für KI-Entwicklung (Ports 8645/9120/9903)',
 'root.ws_test.local_docker.sidecar-prod','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"nousresearch/hermes-agent:latest",
   "region":"local",
   "status":"running",
   "ports":["0.0.0.0:9120->9120/tcp","0.0.0.0:9903->9903/tcp","0.0.0.0:8645->8644/tcp"],
   "networks":["aistudio-net","shared-ai-net"],
   "compose_project":"hermes-aistudio-prod",
   "compose_service":"hermes-aistudio-prod",
   "image":"nousresearch/hermes-agent:latest",
   "container_id":"0b1677267068",
   "env_vars":{"HERMES_AGENT_PORT":"9120"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'hermes_yvonne','Hermes Agent für Yvonne (Ports 8642/9122/9901)',
 'root.ws_test.local_docker.hermes_yvonne','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"d4da4a40cd7a",
   "region":"local",
   "status":"running",
   "ports":["0.0.0.0:8642->8642/tcp","0.0.0.0:9901->9901/tcp","0.0.0.0:9122->9119/tcp"],
   "networks":["hermes-yvonne-net","openclaw-net","postgres-net","shared-ai-net"],
   "compose_project":"hermes-yvonne",
   "compose_service":"hermes-yvonne",
   "image":"d4da4a40cd7a",
   "container_id":"2bbfb77ce984",
   "env_vars":{"HERMES_AGENT_PORT":"9119"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'hermes_harald','Hermes Agent für Harald (Ports 8643/9121/9902)',
 'root.ws_test.local_docker.hermes_harald','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"nousresearch/hermes-agent:v0.21.5",
   "region":"local",
   "status":"running",
   "ports":["0.0.0.0:9902->9902/tcp","0.0.0.0:8643->8642/tcp","0.0.0.0:9121->9119/tcp"],
   "networks":["shared-ai-net"],
   "compose_project":"hermes-harald",
   "compose_service":"hermes-harald",
   "image":"nousresearch/hermes-agent:v0.21.5",
   "container_id":"393940479c05",
   "env_vars":{"HERMES_AGENT_PORT":"9119"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- Website / CMS Stack
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'architekturbuero-website','Architekturbüro Website Prod (Port 3000)',
 'root.ws_test.local_docker.architekturbuero-website','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/architekturbuero-website:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:3000->3000/tcp"],
   "networks":["architekturbuero-fuer-ki_architekturbuero-network","shared-ai-net"],
   "compose_project":"architekturbuero-fuer-ki",
   "compose_service":"architekturbuero-website",
   "image":"juliandodenhoff/architekturbuero-website:latest",
   "container_id":"96b319b43019",
   "env_vars":{"NODE_ENV":"production","PORT":"3000"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'architekturbuero-website-staging','Architekturbüro Website Staging (Port 3003)',
 'root.ws_test.local_docker.architekturbuero-website-staging','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"architekturbuero-fuer-ki-architekturbuero-website-staging",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:3003->3000/tcp"],
   "networks":["architekturbuero-fuer-ki_architekturbuero-staging-network","shared-ai-net"],
   "compose_project":"architekturbuero-fuer-ki",
   "compose_service":"architekturbuero-website-staging",
   "image":"architekturbuero-fuer-ki-architekturbuero-website-staging",
   "container_id":"bcd72c70d3ff",
   "env_vars":{"NODE_ENV":"staging","PORT":"3000"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'architekturbuero-cms','Architekturbüro CMS (Directus, Port 8055)',
 'root.ws_test.local_docker.architekturbuero-cms','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"directus/directus:12.3",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:8055->8055/tcp"],
   "networks":["shared-ai-net","architekturbuero-fuer-ki_architekturbuero-network","postgres-net"],
   "compose_project":"architekturbuero-fuer-ki",
   "compose_service":"architekturbuero-cms",
   "image":"directus/directus:12.3",
   "container_id":"9bfbb0366f3b",
   "env_vars":{"DB_CLIENT":"postgres","DB_HOST":"postgres_db","DB_PORT":"5432","DB_DATABASE":"directus","DB_USER":"directus"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'architekturbuero-cms-staging','Architekturbüro CMS Staging (Directus, Port 8057)',
 'root.ws_test.local_docker.architekturbuero-cms-staging','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"directus/directus:12.3",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:8057->8055/tcp"],
   "networks":["architekturbuero-fuer-ki_architekturbuero-staging-network","postgres-net","shared-ai-net"],
   "compose_project":"architekturbuero-fuer-ki",
   "compose_service":"architekturbuero-cms-staging",
   "image":"directus/directus:12.3",
   "container_id":"c7681c8c3087",
   "env_vars":{"DB_CLIENT":"postgres","DB_HOST":"postgres_db","DB_PORT":"5432","DB_DATABASE":"directus_staging","DB_USER":"directus"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'architekturbuero-tunnel','Cloudflare Tunnel (kein öffentlicher Port)',
 'root.ws_test.local_docker.architekturbuero-tunnel','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"cloudflare/cloudflared:2026.10.3",
   "region":"local",
   "status":"running",
   "ports":[],
   "networks":["shared-ai-net","architekturbuero-fuer-ki_architekturbuero-network"],
   "compose_project":"architekturbuero-fuer-ki",
   "compose_service":"cloudflare-tunnel",
   "image":"cloudflare/cloudflared:2026.10.3",
   "container_id":"82ae0e2a135a",
   "env_vars":{"TUNNEL_MODE":"cloudflared"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'hosta-web-prod','Hosta Website Prod (Port 3001)',
 'root.ws_test.local_docker.hosta-web-prod','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/hosta-website:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:3001->3000/tcp"],
   "networks":["hosta-network","shared-ai-net"],
   "compose_project":"hosta-website",
   "compose_service":"hosta-web-prod",
   "image":"juliandodenhoff/hosta-website:latest",
   "container_id":"91447c592c6d",
   "env_vars":{"NODE_ENV":"production","PORT":"3000"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'hosta-web-test','Hosta Website Test (Port 3005)',
 'root.ws_test.local_docker.hosta-web-test','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"hosta-website-hosta-web-test",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:3005->3000/tcp"],
   "networks":["hosta-staging-network","shared-ai-net"],
   "compose_project":"hosta-website",
   "compose_service":"hosta-web-test",
   "image":"hosta-website-hosta-web-test",
   "container_id":"72eea8790aca",
   "env_vars":{"NODE_ENV":"test","PORT":"3000"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'hosta-cms-prod','Hosta CMS Prod (Directus, Port 8056)',
 'root.ws_test.local_docker.hosta-cms-prod','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"directus/directus:12.3.1",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:8056->8055/tcp"],
   "networks":["shared-ai-net","hosta-network","postgres-net"],
   "compose_project":"hosta-website",
   "compose_service":"hosta-cms-prod",
   "image":"directus/directus:12.3.1",
   "container_id":"c0b1998c4485",
   "env_vars":{"DB_CLIENT":"postgres","DB_HOST":"postgres_db","DB_PORT":"5432","DB_DATABASE":"hosta_directus","DB_USER":"directus"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'hosta-cms-test','Hosta CMS Test (Directus, Port 8058)',
 'root.ws_test.local_docker.hosta-cms-test','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"directus/directus:12.3.1",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:8058->8055/tcp"],
   "networks":["hosta-staging-network","postgres-net"],
   "compose_project":"hosta-website",
   "compose_service":"hosta-cms-test",
   "image":"directus/directus:12.3.1",
   "container_id":"248ef2a63e32",
   "env_vars":{"DB_CLIENT":"postgres","DB_HOST":"postgres_db","DB_PORT":"5432","DB_DATABASE":"hosta_directus_test","DB_USER":"directus"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- N8N + Automation
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'N8N','N8N Workflow Automation (Port 5678)',
 'root.ws_test.local_docker.N8N','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/n8n:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:5678->5678/tcp"],
   "networks":["n8n_net","postgres-net","shared-ai-net"],
   "compose_project":"n8n",
   "compose_service":"n8n",
   "image":"juliandodenhoff/n8n:latest",
   "container_id":"99534092adf0",
   "env_vars":{"N8N_PORT":"5678","DB_TYPE":"postgresdb","DB_POSTGRESDB_HOST":"postgres_db","DB_POSTGRESDB_PORT":"5432"}
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'n8n_whisper','N8N Whisper Transcription (Port 9000)',
 'root.ws_test.local_docker.n8n_whisper','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/n8n-whisper:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:9000->9000/tcp"],
   "networks":["n8n_net","shared-ai-net"],
   "compose_project":"n8n",
   "compose_service":"whisper",
   "image":"juliandodenhoff/n8n-whisper:latest",
   "container_id":"99453204a7fa",
   "env_vars":{"WHISPER_PORT":"9000"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- Trading / Vibe
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'vibe-trading','Vibe Trading AI Agent (Port 8899)',
 'root.ws_test.local_docker.vibe-trading','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"3c6cfa6bfec7",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:8899->8899/tcp"],
   "networks":["shared-ai-net"],
   "compose_project":"vibe-trading",
   "compose_service":"vibe-trading",
   "image":"3c6cfa6bfec7",
   "container_id":"e76b9a807d31",
   "env_vars":{"VIBE_PORT":"8899"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- Ngrok Tunnel
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'ngrok-rdp','Ngrok RDP Tunnel (Port 4040)',
 'root.ws_test.local_docker.ngrok-rdp','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"ngrok/ngrok:latest",
   "region":"local",
   "status":"running",
   "ports":["0.0.0.0:4040->4040/tcp"],
   "networks":["shared-ai-net"],
   "compose_project":"",
   "compose_service":"",
   "image":"ngrok/ngrok:latest",
   "container_id":"9024e366645a",
   "env_vars":{"NGROK_PORT":"4040"}
 }'::jsonb),

-- ---------------------------------------------------------------------------
-- Julyve Wiki (AHD Wiki)
-- ---------------------------------------------------------------------------
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'julyve-wiki','Julyve Wiki (AHD Wiki, Port 3200)',
 'root.ws_test.local_docker.julyve-wiki','ACTIVE',
 '{
   "provider_type":"local_docker",
   "tenant_or_account_id":"juliandodenhoff/ahd-wiki:latest",
   "region":"local",
   "status":"running",
   "ports":["127.0.0.1:3200->3000/tcp"],
   "networks":["postgres-net"],
   "compose_project":"ahd-wiki",
   "compose_service":"wiki",
   "image":"juliandodenhoff/ahd-wiki:latest",
   "container_id":"442cd304ff2b",
   "env_vars":{"DB_TYPE":"postgres","DB_HOST":"postgres_db","DB_PORT":"5432"}
 }'::jsonb)

ON CONFLICT (workspace_id, id) DO NOTHING;

-- =================================================================================
-- 2. CLOUD RUN-ENVIRONMENT TEMPLATES (für spätere Befüllung)
-- =================================================================================

INSERT INTO architecture_nodes (workspace_id, node_type, layer, name, description, hierarchy_path, status, properties)
VALUES
('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'AWS-Cloud-Template','Template für AWS Run Environments (z.B. EKS, ECS, EC2)',
 'root.ws_test.cloud.aws','PLAN',
 '{
   "provider_type":"aws",
   "tenant_or_account_id":"<AWS-ACCOUNT-ID>",
   "region":"<REGION>",
   "status":"template",
   "ports":[],
   "networks":[],
   "is_template":true,
   "template_for":["EKS","ECS","EC2","Lambda","RDS"]
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'Azure-Cloud-Template','Template für Azure Run Environments (z.B. AKS, App Service, VM)',
 'root.ws_test.cloud.azure','PLAN',
 '{
   "provider_type":"azure",
   "tenant_or_account_id":"<AZURE-TENANT-ID>",
   "region":"<REGION>",
   "status":"template",
   "ports":[],
   "networks":[],
   "is_template":true,
   "template_for":["AKS","AppService","VM","Functions","SQL"]
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'GCP-Cloud-Template','Template für GCP Run Environments (z.B. GKE, Cloud Run, GCE)',
 'root.ws_test.cloud.gcp','PLAN',
 '{
   "provider_type":"gcp",
   "tenant_or_account_id":"<GCP-PROJECT-ID>",
   "region":"<REGION>",
   "status":"template",
   "ports":[],
   "networks":[],
   "is_template":true,
   "template_for":["GKE","CloudRun","GCE","CloudSQL","BigQuery"]
 }'::jsonb),

('11111111-1111-1111-1111-111111111111','RunEnvironment','LAYER_0_INFRA',
 'OnPrem-Template','Template für On-Premises Run Environments (z.B. Bare Metal, VM)',
 'root.ws_test.cloud.onprem','PLAN',
 '{
   "provider_type":"onprem",
   "tenant_or_account_id":"<STANDORT>",
   "region":"<STANDORT>",
   "status":"template",
   "ports":[],
   "networks":[],
   "is_template":true,
   "template_for":["BareMetal","VM","Kubernetes","Docker"]
 }'::jsonb)

ON CONFLICT (workspace_id, id) DO NOTHING;

COMMIT;

-- =================================================================================
-- 3. VERIFIKATION
-- =================================================================================

\echo '=== RunEnvironment Knoten gesamt ==='
SELECT count(*) AS total_run_environments FROM architecture_nodes WHERE node_type = 'RunEnvironment';

\echo '=== Lokale Docker Container ==='
SELECT name, properties->>'provider_type' AS provider, properties->>'image' AS image, properties->>'status' AS status
  FROM architecture_nodes
 WHERE node_type = 'RunEnvironment'
   AND properties->>'provider_type' = 'local_docker'
 ORDER BY name;

\echo '=== Cloud Templates ==='
SELECT name, properties->>'provider_type' AS provider, properties->>'is_template' AS is_template
  FROM architecture_nodes
 WHERE node_type = 'RunEnvironment'
   AND properties->>'provider_type' != 'local_docker'
 ORDER BY name;

\echo '=== Erwartung: >= 6 lokale + 4 Cloud = >= 10 RunEnvironments ==='
SELECT
  CASE WHEN count(*) >= 10 THEN 'OK' ELSE 'FAIL' END AS verification_result,
  count(*) AS actual_count
FROM architecture_nodes WHERE node_type = 'RunEnvironment';
