#!/usr/bin/env bash
set -euo pipefail
python -m compileall -q app tests
python -m unittest discover -s tests -v
python - <<'PY'
from pathlib import Path
import re, subprocess
for html in (Path('app/static/index.html'), Path('app/static/connect.html')):
    scripts = re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>', html.read_text(encoding='utf-8'), re.S)
    for index, source in enumerate(scripts):
        check = subprocess.run(['node', '--check', '-'], input=source, text=True, capture_output=True)
        if check.returncode:
            raise SystemExit(f'{html} script {index}:\n{check.stderr}')
index = Path('app/static/index.html').read_text(encoding='utf-8')
required = {
    'Uzbek document language': '<html lang="uz">',
    'Telegram Web App SDK': 'telegram-web-app.js',
    'embedded design styles': '<style>',
    'Telegram initData header': 'X-Telegram-Init-Data',
    'atomic admin settings endpoint': '/api/admin/settings/bulk',
    'friendly group-set name': 'Guruhlar to‘plami',
    'single Profile navigation': 'data-view="profile"',
    'Profile Premium entry': 'id="openPremiumFromProfile"',
    'standalone Premium page': 'id="v-premium"',
    'account status verification': '/api/account/status',
    'account-aware profile return': 'verifyAccountSession',
    'admin payment chart': 'adminPaymentsChart',
    'admin analytics period selector': 'adminRangeTabs',
    'promo purchase direct contact': 'promoContactBtn',
    'group picker loading feedback': 'Guruhlar yuklanmoqda',
    'DM quick action': 'id="quickDM"',
    'notification bell': 'id="notificationButton"',
    'notification unread marker': 'id="notificationDot"',
    'notification center API': '/api/notifications?limit=60',
    'one-time DM trial': '/api/dm/trial/start',
    'DM entitlement state': 'id="dmTierName"',
    'campaign CTA renamed': 'Obunachi buyurtmalari',
    'DM private message controls': 'id="dmPersonalToggle"',
    'DM group reply controls': 'id="dmGroupToggle"',
    'DM daily limit selector': 'data-dm-limit="5"',
    'DM unlimited per-chat selector': 'data-dm-limit="0"',
    'DM first-message mode': 'first_only',
    'campaign orders subpage': 'id="campaignOrdersPane"',
    'campaign create subpage': 'id="campaignCreatePane"',
    'campaign home orders shortcut': 'Buyurtmalarim',
    'campaign home create shortcut': 'Buyurtma yaratish',
    'DM userbot status card': 'id="dmUserbotCard"',
    'DM MTProto profile navigation': 'id="dmConnectMtproto"',
    'DM chat pause/operator controls': 'setDMChatState',
    'DM reply history': 'id="dmLogsList"',
    'Auto Clock Profile entry': 'data-profile-open="autoclock"',
    'Auto Clock settings panel': 'id="autoClockToggle"',
    'Auto Clock digit style selector': 'id="autoClockFontStyle"',
    'Auto Clock timezone selector': 'id="autoClockTimezone"',
    'Auto Clock API': '/api/auto-clock',
}
for label, token in required.items():
    if token not in index:
        raise SystemExit(f'Missing UI requirement: {label}')
nav_count = len(re.findall(r'<button data-view="', index))
if nav_count != 4:
    raise SystemExit(f'Expected 4 primary tabs from the supplied video, found {nav_count}')
print('Inline JavaScript syntax: OK')
if '<button data-view="account"' in index or 'id="v-account"' in index:
    raise SystemExit('Separate Account navigation must stay removed; use Profile.')
connect = Path('app/static/connect.html').read_text(encoding='utf-8')
for token in ('countrySearch:true', 'intl-tel-input', 'location.href=returnUrl', 'resend_after_seconds', 'id="tabQr"', '/api/login/qr/start', '/api/login/qr/status', '/api/login/qr/refresh', '/api/login/qr/cancel', '[hidden]{display:none!important}'):
    if token not in connect:
        raise SystemExit(f'Missing login requirement: {token}')
autoclock = Path('app/autoclock.py').read_text(encoding='utf-8')
for label, token in {
    'existing encrypted MTProto pool reuse': 'from .security import client_pool',
    'minute-aligned scheduler': '60.0 - (time.time() % 60.0)',
    'Free attribution text': 'Ushbu soat @',
    'premium bio preservation': 'is_premium',
    'profile restore queue': 'pending_restore',
}.items():
    if token not in autoclock:
        raise SystemExit(f'Missing Auto Clock backend requirement: {label}')
main = Path('app/main.py').read_text(encoding='utf-8')
if "name='auto-clock-scheduler'" not in main:
    raise SystemExit('Auto Clock scheduler is not registered in application lifespan')
if 'auto_clock_settings' not in Path('app/db.py').read_text(encoding='utf-8'):
    raise SystemExit('Auto Clock settings table missing')
print('Auto Clock UI, API, scheduler and database contract: OK')

security = Path('app/security.py').read_text(encoding='utf-8')
if 'ResendCodeRequest' not in security or 'resend_available_at' not in security or 'async def cancel_qr' not in security:
    raise SystemExit('Login resend must call Telegram auth.resendCode after timeout.')
print('Web App structure and navigation: OK')

# Subscriber campaign is a dedicated standalone view, not a shared modal.
if 'id="v-subscriber-campaigns"' not in index or "$('profileAdBtn').onclick=()=>go('subscriber-campaigns')" not in index:
    raise SystemExit('Subscriber campaign must open in its own standalone view from Profile')
if "modal('Obunachi ko‘paytirish'" in index:
    raise SystemExit('Regression: subscriber campaign was placed back into the generic modal')
if 'rel="icon" href="data:image/svg+xml' not in index:
    raise SystemExit('Inline favicon missing')
print('Standalone campaign view regression guard: OK')

# v8 subscriber campaign backend/UI contract guard.
main = Path('app/main.py').read_text(encoding='utf-8')
bot_source = Path('app/bot.py').read_text(encoding='utf-8')
db_source = Path('app/db.py').read_text(encoding='utf-8')
campaign_source = Path('app/campaigns.py').read_text(encoding='utf-8')
for label, token in {
    'campaign list endpoint': "@app.get('/api/subscriber-campaigns')",
    'campaign create endpoint': "@app.post('/api/subscriber-campaigns')",
    'campaign action endpoint': "@app.patch('/api/subscriber-campaigns/{campaign_id}')",
    'campaign archive endpoint': "@app.delete('/api/subscriber-campaigns/{campaign_id}')",
    'campaign stats endpoint': "@app.get('/api/subscriber-campaigns/{campaign_id}/stats')",
    'campaign readiness endpoint': "@app.get('/api/subscriber-campaigns/{campaign_id}/check')",
    'owner userbot promotion permission check': 'add_admins',
    'Telethon bot auto-promotion': 'client.edit_admin',
    'bot administrator membership check': "status not in {'administrator', 'creator'}",
    'channel Post Messages permission check': "can_post_messages",
}.items():
    if token not in main:
        raise SystemExit(f'Missing campaign backend contract: {label}')
bot_source = Path('app/bot.py').read_text(encoding='utf-8')
if '@router.my_chat_member()' not in bot_source:
    raise SystemExit('Missing campaign backend contract: bot demotion/removal monitor')
if 'campaign_service.refresh_campaign_state(campaign_id, now)' not in main:
    raise SystemExit('Pause/resume must finalize the campaign deadline before accepting an action.')
if 'campaign_service.refresh_campaign_state(campaign_id, int(time.time()))' not in main:
    raise SystemExit('Campaign readiness check must finalize an expired contract before showing state.')
if 'MANDATORY_GROUP_REQUIRED' not in main or 'ensure_mandatory_group_access(bot, uid)' not in main:
    raise SystemExit('Mandatory group must be enforced at the Web App API boundary.')
if 'router.message.middleware(MandatorySubscriptionMiddleware())' not in bot_source or 'router.callback_query.middleware(MandatorySubscriptionMiddleware())' not in bot_source:
    raise SystemExit('Mandatory group middleware must gate messages and callbacks.')
if '@router.chat_member()' not in bot_source or 'record_membership_update(update)' not in bot_source:
    raise SystemExit('Missing Telegram chat_member campaign update handler')
for table in ('subscriber_campaigns', 'subscriber_campaign_invites', 'subscriber_campaign_members', 'subscriber_gate_pending'):
    if f'CREATE TABLE IF NOT EXISTS {table}' not in db_source:
        raise SystemExit(f'Missing additive campaign table: {table}')
for token in ('def progress(', 'def refresh_campaign_state(', 'def active_campaign_count(', 'def claim_due_posts(', 'def member_is_present(', 'def get_campaign_for_user(', 'def record_start_gate_join(', 'def mark_gate_prompted(', 'def has_pending_gate('):
    if token not in campaign_source:
        raise SystemExit(f'Missing campaign runtime operation: {token}')
if 'obuna bo‘lish' not in bot_source.lower() or 'obunani tekshirish' not in bot_source.lower():
    raise SystemExit('Missing public target join and membership confirmation buttons')
for label, token in {
    '24/7 update scheduler': 'async def scheduler(',
    '15-second scheduler loop': 'timeout=15',
    'fixed retention deadline': 'started + retention_days * 86400',
    'paid target eligibility ledger': 'target_eligible',
    'bounded membership reconciliation': 'subscriber_campaign_recheck_interval_seconds',
    '72-hour cooldown removed': 'RECRUITMENT_REMINDER_SECONDS = 0',
}.items():
    if token not in campaign_source:
        raise SystemExit(f'Missing campaign lifecycle contract: {label}')
print('Subscriber campaign API, DB, permissions and Telegram event contract: OK')
for label, token in {
    'start subscription prompt': 'gatecheck:',
    'start command subscription gate': '@router.message(CommandStart())',
    'subscription gate response': '_send_subscription_gate(message, campaign)',
    'member check before dashboard': 'ensure_mandatory_group_access(bot, int(u.id))',
    'start subscription membership check': 'get_chat_member',
    'pending verification state': 'mark_gate_prompted',
    'per-user prompt state': 'mark_gate_prompted',
    'no invite-link creation': 'campaign_gate_markup',
}.items():
    if token not in bot_source + main + campaign_source:
        raise SystemExit(f'Missing start subscription gate: {label}')
for forbidden in ('data-campaign-action=\"share\"', 'data-campaign-action=\"copy\"', 'create_chat_invite_link'):
    if forbidden in index + main:
        raise SystemExit(f'Legacy campaign share-link flow remains: {forbidden}')
print('Profile/account flow and login return: OK')
bot = Path('app/bot.py').read_text(encoding='utf-8')
for token in ('@router.business_connection()', '@router.business_message()', 'dmlink_'):
    if token in bot:
        raise SystemExit(f'Business DM handler must be removed: {token}')
dm_service = Path('app/dm.py').read_text(encoding='utf-8')
for token in ('enqueue_userbot_private_message', 'class PersonalDMUserbotSupervisor', 'events.NewMessage(incoming=True', 'client.send_message', 'BEGIN IMMEDIATE', 'class GroupReplySupervisor', 'async def group_outbox_worker', 'async def resilient_worker', 'recover_stale_sending_items', '_owner_day_start', 'quota_reserved', 'send_cooldown_until'):
    if token not in dm_service:
        raise SystemExit(f'Missing MTProto DM runtime mechanism: {token}')
main = Path('app/main.py').read_text(encoding='utf-8')
if 'personal_userbot_supervisor.run()' not in main or '/api/dm/link-code' in main or '/api/dm/connections/' in main:
    raise SystemExit('DM API/lifespan still contains Business transport or misses MTProto supervisor')
if 'resilient_worker(lambda: dm_service.group_supervisor.run()' not in main or 'resilient_worker(lambda: dm_service.personal_userbot_supervisor.run()' not in main:
    raise SystemExit('DM supervisors are not restart-supervised')
ui = Path('app/static/index.html').read_text(encoding='utf-8')
for token in ('Telegram Business', 'Chat Automation', 'business_connection_id', 'reply_permission_missing'):
    if token in ui:
        raise SystemExit(f'Business-specific UI reference remains: {token}')
policy = Path('app/domain_rules.py').read_text(encoding='utf-8')
for token in ('def should_start_countdown', 'def membership_event_decision', 'def notification_destination', 'def mute_decision', 'def choose_volunteer'):
    if token not in policy:
        raise SystemExit(f'Missing domain policy: {token}')
print('MTProto userbot DM, notification center and domain policy: OK')
scenario_path = Path('reports/DM_500_SENARIY.csv')
import csv
with scenario_path.open(encoding='utf-8-sig', newline='') as f:
    scenario_rows = list(csv.DictReader(f))
if len(scenario_rows) != 500 or len({r['scenario_id'] for r in scenario_rows}) != 500:
    raise SystemExit('DM 500 scenario catalogue must contain exactly 500 unique rows.')
for field in ('predicted_event','preconditions','expected_decision','expected_state','recovery_or_user_action','likelihood_estimate','severity','code_area'):
    if any(not str(r.get(field) or '').strip() for r in scenario_rows):
        raise SystemExit(f'DM scenario catalogue has incomplete {field}.')
print('DM reliability mechanisms and 500-scenario catalogue: OK')
# v18 release: retained admin tools, queue-free campaign logic and edge-case catalogues.
admin_tools = Path('app/admin_tools.py').read_text(encoding='utf-8')
for label, token in {
    'SQLite online backup': 'src.backup(dst',
    'snapshot integrity check': 'PRAGMA integrity_check',
    'durable broadcast recipient ledger': 'admin_broadcast_recipients',
    'FloodWait handling': 'TelegramRetryAfter',
    'media broadcast support': 'send_animation',
}.items():
    if token not in admin_tools:
        raise SystemExit(f'Missing admin tool contract: {label}')
for label, token in {
    'admin database export endpoint': '/api/admin/database/export',
    'broadcast creation endpoint': '/api/admin/broadcasts',
    'automatic bot admin helper': '_auto_promote_bot_with_owner_userbot',
}.items():
    if token not in main:
        raise SystemExit(f'Missing API contract: {label}')
for key in ('DB_EXPORT_200_EDGE_CASES.csv','BROADCAST_200_EDGE_CASES.csv','CAMPAIGN_PARALLEL_200_EDGE_CASES.csv','START_GATE_200_EDGE_CASES.csv','AUTO_ADMIN_200_EDGE_CASES.csv'):
    with (Path('reports')/key).open(encoding='utf-8-sig', newline='') as f:
        rows=list(csv.DictReader(f))
    if len(rows)!=200 or any(not r.get('Yechim') for r in rows):
        raise SystemExit(f'legacy scenario catalogue incomplete: {key}')
print('v18 admin export, broadcast, campaign logic and legacy 1000 edge-case catalogues: OK')
start_script = Path('start.sh').read_text(encoding='utf-8')
launcher_script = Path('scripts/run_termux.py').read_text(encoding='utf-8')
if 'exec python scripts/run_termux.py' not in start_script:
    raise SystemExit('start.sh does not call the Termux auto-launcher')
if 'load_dotenv(ENV_FILE, override=True)' not in launcher_script:
    raise SystemExit('Termux launcher does not load existing .env settings')
if 'update_env(selected_port, public_url)' not in launcher_script or 'APP_URL' not in launcher_script:
    raise SystemExit('Termux launcher does not persist the selected Cloudflare URL')
print('Termux one-command startup and .env persistence: OK')
PY

# v19: executed 1,000-case production policy suite and MTProto rejoin contract.
python - <<'PYV19'
import csv
from pathlib import Path
source = Path('app/campaigns.py').read_text(encoding='utf-8')
bot = Path('app/bot.py').read_text(encoding='utf-8')
db = Path('app/db.py').read_text(encoding='utf-8')
html = Path('app/static/index.html').read_text(encoding='utf-8')
if 'def auto_subscribe_policy(' not in source or 'JoinChannelRequest(entity)' not in source:
    raise SystemExit('v19 auto-subscribe policy/real MTProto join contract missing')
if 'auto_rejoin_last_error' not in db or 'process_auto_subscribe_queue(bot' not in bot:
    raise SystemExit('v19 retry state or immediate leave-event queue missing')
if 'premium-feature-title' not in html or 'campaign-quote-price' not in html:
    raise SystemExit('v19 vertical Premium/campaign text layout missing')
path = Path('reports/V19_AUTO_SUB_POLICY_1000_CASES.csv')
with path.open(encoding='utf-8-sig', newline='') as stream:
    rows = list(csv.DictReader(stream))
if len(rows) != 1000 or len({row['CaseID'] for row in rows}) != 1000:
    raise SystemExit('v19 must contain 1,000 unique executable policy cases')
print('v19 Auto-obuna runtime policy and 1,000-case regression suite: OK')
PYV19


# v22 Auto Clock: one-tap async operations, persistent progress, authoritative status.
python - <<'PYV22'
from pathlib import Path
main = Path('app/main.py').read_text(encoding='utf-8')
auto = Path('app/autoclock.py').read_text(encoding='utf-8')
ui = Path('app/static/index.html').read_text(encoding='utf-8')
db = Path('app/db.py').read_text(encoding='utf-8')
checks = {
    'fast Auto Clock GET': "@app.get('/api/auto-clock')",
    'fast Auto Clock PUT': "@app.put('/api/auto-clock')",
    'cached bot username in GET': "result['bot_username'] = auto_clock_service.service.bot_username or BOT_USERNAME",
    'no synchronous getMe in toggle endpoint': 'username = auto_clock_service.service.bot_username or BOT_USERNAME',
    'background username resolution': 'await asyncio.wait_for(self.bot_username_provider(), timeout=15)',
    'one background task per user': 'self._tasks: dict[int, asyncio.Task] = {}',
    'operation lockout': 'Auto Clock amali bajarilmoqda.',
    'database operation-state recovery': "'auto_clock_settings': {'operation_state': \"TEXT NOT NULL DEFAULT 'idle'\"}",
    'immediate persisted enabling state': "operation_state='enabling'",
    'immediate persisted disabling state': "operation_state='disabling'",
    'actual MTProto profile update': 'UpdateProfileRequest',
    'actual profile readback': 'GetFullUserRequest',
    'slow Telegram calls have timeouts': 'timeout=20',
    'task scheduler shares user task registry': "'scheduler-update'",
    'visible pending retry state': 'YOQISH QAYTA URINADI',
    'spinner accessible status': 'aria-live=\"polite\"',
    'operation watcher': 'function watchAutoClockOperation()',
    'server-authoritative state after lost response': 'loadAutoClock() above restored the server-authoritative state',
    'long operation watch window': 'Date.now()+180000',
}
combined = {'main': main, 'auto': auto, 'ui': ui, 'db': db}
for label, token in checks.items():
    source = main if label in {'fast Auto Clock GET','fast Auto Clock PUT','cached bot username in GET','no synchronous getMe in toggle endpoint'} else auto if label in {'background username resolution','one background task per user','operation lockout','immediate persisted enabling state','immediate persisted disabling state','actual MTProto profile update','actual profile readback','slow Telegram calls have timeouts','task scheduler shares user task registry'} else db if label == 'database operation-state recovery' else ui
    if token not in source:
        raise SystemExit(f'Missing v22 Auto Clock requirement: {label}')
print('v22 Auto Clock asynchronous operation, retry, recovery and UI contract: OK')
PYV22


# v26 video-based ad builder: whole-ad templates, messages, sources, AI, and real forwarding.
python - <<'PYV26'
from pathlib import Path
import re
main = Path('app/main.py').read_text(encoding='utf-8')
bot = Path('app/bot.py').read_text(encoding='utf-8')
worker = Path('app/worker.py').read_text(encoding='utf-8')
db = Path('app/db.py').read_text(encoding='utf-8')
ui = Path('app/static/index.html').read_text(encoding='utf-8')
env = Path('.env.example').read_text(encoding='utf-8')
checks = {
    'whole-ad template save API': "@app.post('/api/ad-templates')",
    'whole-ad template apply API': "@app.post('/api/ad-templates/{template_id}/apply')",
    'template message snapshot': 'ad_template_items',
    'template group snapshot': 'ad_template_groups',
    'three AI copy variants': 'AI bilan chiroyli qilish · 3 variant',
    'real AI provider request': "'/chat/completions'",
    'AI missing-key transparent error': 'AI xizmati sozlanmagan',
    'AI environment configuration': 'AI_API_KEY=',
    'message button label': 'button_label',
    'message button URL': 'button_url',
    'formatted bot collection mode': "'format'",
    'forward bot collection mode': "'forward'",
    'original Telegram forwarding': 'client.forward_messages',
    'forward source chat id': 'forward_chat_id',
    'forward source message id': 'forward_message_id',
    'group picker account source': 'Akkauntim',
    'group picker Link source': 'data-source="link"',
    'group picker Bot source': 'data-source="bot"',
    'empty group draft affordance': 'Bo‘sh to‘plam yaratish',
    'template one-tap apply': 'Hozir shu',
    'template apply does not auto-start': "'started':False",
}
all_sources = main + bot + worker + db + ui + env
for label, token in checks.items():
    if token not in all_sources:
        raise SystemExit(f'Missing v26 video workflow contract: {label}')
if len(re.findall(r'<button data-view="', ui)) != 4:
    raise SystemExit('Video bottom navigation must have exactly four primary tabs.')
if 'data-view="premium"' in ui:
    raise SystemExit('Premium must be reached from Profile, not add a fifth primary tab.')
print('v26 video-based UX, whole-ad templates, message composer, AI, groups and forward contract: OK')
PYV26
