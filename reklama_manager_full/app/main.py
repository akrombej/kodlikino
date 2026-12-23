from __future__ import annotations
import asyncio, os, time, secrets, string, logging, json, shutil, uuid, re
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from dotenv import load_dotenv
load_dotenv()
from pathlib import Path
from typing import Any
from fastapi import FastAPI, Header, HTTPException, Depends, Request, Query, Response, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import db, dm as dm_service, campaigns as campaign_service, autoclock as auto_clock_service, admin_tools
from .security import (validate_webapp_init_data, login_manager, ticket_owner, client_pool,
                       create_login_ticket, verify_pin, API_ID as TG_API_ID, API_HASH as TG_API_HASH)
from .bot import bot, start_bot_polling, stop_bot
from .worker import manager as process_manager

logging.basicConfig(level=os.getenv('LOG_LEVEL','INFO'), format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log = logging.getLogger('reklama_manager')
BASE = Path(__file__).resolve().parent
STATIC = BASE / 'static'
ADMIN_IDS = {int(x.strip()) for x in os.getenv('ADMIN_IDS','').split(',') if x.strip().isdigit()}
BOT_USERNAME = os.getenv('BOT_USERNAME','').lstrip('@')
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME','').lstrip('@')
from .public_url import normalize_public_app_url
APP_URL = normalize_public_app_url(os.getenv('APP_URL', ''))
MEDIA_DIR = Path(os.getenv('MEDIA_DIR', str(BASE.parent / 'data' / 'media')))
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATE_MEDIA_DIR = Path(os.getenv('DATA_DIR', str(BASE.parent / 'data'))) / 'template_media'
TEMPLATE_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
AI_API_KEY = os.getenv('AI_API_KEY', '').strip()
AI_BASE_URL = os.getenv('AI_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
AI_MODEL = os.getenv('AI_MODEL', 'gpt-4o-mini').strip()

@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if not BOT_USERNAME:
        try:
            identity = await asyncio.wait_for(bot.get_me(), timeout=15)
            globals()['BOT_USERNAME'] = str(getattr(identity, 'username', '') or '').lstrip('@')
        except Exception as exc:
            log.warning('Bot username could not be resolved during startup: %s', type(exc).__name__)
    if BOT_USERNAME:
        auto_clock_service.service.bot_username = BOT_USERNAME
    admin_tools.init_admin_tools()
    bot_task = asyncio.create_task(start_bot_polling(), name='telegram-bot-polling')
    dm_stop_event = asyncio.Event()
    campaign_stop_event = asyncio.Event()
    auto_clock_stop_event = asyncio.Event()
    campaign_task = asyncio.create_task(campaign_service.scheduler(bot, campaign_stop_event), name='subscriber-campaign-scheduler')
    auto_clock_task = asyncio.create_task(auto_clock_service.service.scheduler(auto_clock_stop_event), name='auto-clock-scheduler')
    broadcast_stop_event = asyncio.Event()
    broadcast_task = asyncio.create_task(dm_service.resilient_worker(lambda: admin_tools.broadcast_worker(bot, broadcast_stop_event), broadcast_stop_event, 'admin-broadcast-worker'), name='admin-broadcast-worker')
    dm_outbox_task = asyncio.create_task(dm_service.resilient_worker(lambda: dm_service.outbox_worker(bot, dm_stop_event), dm_stop_event, 'dm-outbox-worker'), name='dm-outbox-worker')
    dm_group_task = asyncio.create_task(dm_service.resilient_worker(lambda: dm_service.group_supervisor.run(), dm_stop_event, 'dm-group-reply-supervisor'), name='dm-group-reply-supervisor')
    dm_group_outbox_task = asyncio.create_task(dm_service.resilient_worker(lambda: dm_service.group_outbox_worker(dm_stop_event), dm_stop_event, 'dm-group-outbox-worker'), name='dm-group-outbox-worker')
    dm_userbot_task = asyncio.create_task(dm_service.resilient_worker(lambda: dm_service.personal_userbot_supervisor.run(), dm_stop_event, 'dm-personal-userbot-supervisor'), name='dm-personal-userbot-supervisor')
    async def cleanup_login_sessions():
        while True:
            await asyncio.sleep(60)
            await login_manager.cleanup()
    cleanup_task = asyncio.create_task(cleanup_login_sessions(), name='login-session-cleanup')
    await asyncio.sleep(0.2)
    try:
        await process_manager.restore()
        yield
    finally:
        for pid in list(process_manager.tasks):
            await process_manager.stop(pid, 'Server o‘chmoqda')
        dm_stop_event.set()
        campaign_stop_event.set()
        auto_clock_stop_event.set()
        broadcast_stop_event.set()
        await dm_service.group_supervisor.stop()
        await dm_service.personal_userbot_supervisor.stop()
        for task in (dm_outbox_task, dm_group_outbox_task, dm_group_task, dm_userbot_task, campaign_task, auto_clock_task, broadcast_task):
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
        await client_pool.close_all()
        await login_manager.cleanup()
        cleanup_task.cancel()
        try: await cleanup_task
        except asyncio.CancelledError: pass
        bot_task.cancel()
        try: await bot_task
        except asyncio.CancelledError: pass
        except Exception: log.exception('Telegram bot polling task ended with an error')
        await stop_bot()

app = FastAPI(title='Reklama Manager', version='26.0.0', lifespan=lifespan)
app.mount('/static', StaticFiles(directory=str(STATIC)), name='static')


class LoginStart(BaseModel):
    ticket: str
    phone: str
    telegram_only: bool = True
class LoginCode(BaseModel):
    ticket: str
    code: str
class LoginPassword(BaseModel):
    ticket: str
    password: str
class LoginFinish(BaseModel):
    ticket: str
    pin: str
class TicketModel(BaseModel):
    ticket: str
class AutoSubscribePatch(BaseModel):
    auto_subscribe: bool | None = None
    auto_archive: bool | None = None
    auto_mute: bool | None = None
class AutoClockPatch(BaseModel):
    enabled: bool | None = None
    font_style: str | None = Field(default=None, max_length=40)
    time_format: str | None = Field(default=None, max_length=8)
    timezone: str | None = Field(default=None, max_length=80)
class TextSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    notify_bot: bool = True
class GroupInput(BaseModel):
    id: int
    title: str = Field(min_length=1, max_length=300)
    kind: str = 'group'
    username: str | None = Field(default=None, max_length=64)
    link: str | None = Field(default=None, max_length=500)
class GroupSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    groups: list[GroupInput]
    auto_remove: bool = False
class GroupSetPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    add: list[GroupInput] = Field(default_factory=list)
    remove: list[int] = Field(default_factory=list)
    auto_remove: bool | None = None

class TextItemCreate(BaseModel):
    content_type: str = Field(default='text', pattern='^(text|button)$')
    text: str = Field(min_length=1, max_length=4000)
    button_label: str | None = Field(default=None, max_length=64)
    button_url: str | None = Field(default=None, max_length=500)
    parse_mode: str = Field(default='plain', pattern='^(plain|html)$')

class TextItemPatch(BaseModel):
    text: str | None = Field(default=None, max_length=4000)
    button_label: str | None = Field(default=None, max_length=64)
    button_url: str | None = Field(default=None, max_length=500)
    parse_mode: str | None = Field(default=None, pattern='^(plain|html)$')

class AdTemplateCreate(BaseModel):
    process_id: int
    name: str = Field(min_length=1, max_length=80)

class AdTemplateRename(BaseModel):
    name: str = Field(min_length=1, max_length=80)

class GroupResolve(BaseModel):
    source: str = Field(pattern='^(link|bot)$')
    value: str = Field(min_length=3, max_length=500)

class BotComposeRequest(BaseModel):
    mode: str = Field(default='format', pattern='^(format|forward)$')

class AIRewriteRequest(BaseModel):
    text: str = Field(min_length=10, max_length=4000)
    tone: str = Field(default='professional', pattern='^(professional|friendly|sales|concise)$')

class ProcessCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    group_set_id: int
    text_set_id: int
    cycle_minutes: int | None = None
    group_delay_seconds: int | None = None
    reply_enabled: bool = False
    final_ad_enabled: bool = False
class ProcessStart(BaseModel):
    risk_confirmed: bool = False
class ProcessPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    group_set_id: int | None = None
    text_set_id: int | None = None
    cycle_minutes: int | None = None
    group_delay_seconds: int | None = None
    reply_enabled: bool | None = None
    final_ad_enabled: bool | None = None
class DMSettingsPatch(BaseModel):
    personal_enabled: bool | None = None
    personal_reply_mode: str | None = Field(default=None, pattern='^(first_only|every_message)$')
    personal_text: str | None = Field(default=None, max_length=4096)
    personal_reply_to: bool | None = None
    personal_daily_limit: int | None = None
    personal_delay_min: int | None = None
    personal_delay_max: int | None = None
    personal_schedule_enabled: bool | None = None
    personal_schedule_mode: str | None = Field(default=None, pattern='^(every_day|weekdays|weekends)$')
    personal_work_start: str | None = Field(default=None, pattern='^([01]\\d|2[0-3]):[0-5]\\d$')
    personal_work_end: str | None = Field(default=None, pattern='^([01]\\d|2[0-3]):[0-5]\\d$')
    personal_timezone: str | None = Field(default=None, max_length=64)
    personal_work_reply: str | None = Field(default=None, max_length=4096)
    personal_off_reply: str | None = Field(default=None, max_length=4096)
    personal_greeting_reply: str | None = Field(default=None, max_length=4096)
    personal_greetings_enabled: bool | None = None
    group_reply_enabled: bool | None = None
    group_reply_text: str | None = Field(default=None, max_length=4096)
    group_reply_to: bool | None = None
    group_delay_min: int | None = None
    group_delay_max: int | None = None
    group_daily_limit: int | None = None
    manual_pause_minutes: int | None = None

class DMTestModel(BaseModel):
    kind: str = Field(default='personal', pattern='^(personal|group)$')
    sample_text: str = Field(default='Assalomu alaykum, ma’lumot bera olasizmi?', max_length=2000)
class DMReplyRuleCreate(BaseModel):
    title: str = Field(min_length=2, max_length=60)
    match_type: str = Field(default='contains', pattern='^(contains|exact|starts_with)$')
    match_value: str = Field(default='', max_length=200)
    reply_text: str = Field(min_length=1, max_length=4096)
    priority: int = Field(default=50, ge=0, le=100)
    is_enabled: bool = True
class DMReplyRulePatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=60)
    match_type: str | None = Field(default=None, pattern='^(contains|exact|starts_with)$')
    match_value: str | None = Field(default=None, max_length=200)
    reply_text: str | None = Field(default=None, min_length=1, max_length=4096)
    priority: int | None = Field(default=None, ge=0, le=100)
    is_enabled: bool | None = None
class DMChatStateModel(BaseModel):
    action: str = Field(pattern='^(pause|resume|operator|exclude|include)$')
    minutes: int = Field(default=60, ge=1, le=10080)
class RedeemModel(BaseModel):
    code: str
class PromoCreate(BaseModel):
    amount: int = Field(gt=0, le=1000000)
    uses: int = Field(default=1, ge=1, le=10000)
    expires_days: int = Field(default=30, ge=1, le=3650)
class AdminSetting(BaseModel):
    key: str
    value: Any
class AdminSettingsBulk(BaseModel):
    settings: dict[str, Any]
class AdminBroadcastPreview(BaseModel):
    content_type: str = Field(pattern='^(text|photo|video|animation|audio|voice|document)$')
    body: str = Field(default='', max_length=4096)
    asset_token: str | None = Field(default=None, max_length=100)
    asset_name: str | None = Field(default=None, max_length=255)

class AdminBroadcastCreate(BaseModel):
    audience: str = Field(pattern='^(all|premium|free|connected|unconnected)$')
    content_type: str = Field(pattern='^(text|photo|video|animation|audio|voice|document)$')
    body: str = Field(default='', max_length=4096)
    asset_token: str | None = Field(default=None, max_length=100)
    asset_name: str | None = Field(default=None, max_length=255)
    scheduled_at: int = Field(default=0, ge=0)

class AdminUserUpdate(BaseModel):
    premium_days: int | None = None
    balance_delta: float | None = None
    balance_note: str | None = None
    revoke_premium: bool | None = None
    plan: str | None = None

class AutoMissionPatch(BaseModel):
    auto_mission: bool

class SubscriberCampaignCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    group_link: str = Field(min_length=5, max_length=300)
    target_count: int = Field(ge=1, le=100000)
    retention_days: int = Field(default=0)
    active_post_enabled: bool = False
    active_post_text: str | None = Field(default=None, max_length=1500)
    active_interval_hours: int = Field(default=24, ge=1, le=87600)
    consent_confirmed: bool = False
    expected_price: int | None = Field(default=None, ge=0, le=1000000000)

class SubscriberCampaignAction(BaseModel):
    action: str = Field(pattern='^(pause|resume)$')



def http_error(exc: Exception):
    if isinstance(exc, HTTPException): return exc
    if isinstance(exc, ValueError): return HTTPException(400, str(exc))
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
        return HTTPException(503, 'Telegram serveriga ulanish amalga oshmadi. Server logidagi MTProto login start yozuvini tekshiring; Telegram DC tarmoq ulanishi javob bermadi.')
    if isinstance(exc, RuntimeError) and str(exc).startswith('Telegram serveriga ulanish yoki kod so‘rash'):
        return HTTPException(503, str(exc))
    if type(exc).__module__.startswith('telethon.errors'):
        seconds=getattr(exc,'seconds',None)
        if seconds is not None:
            return HTTPException(429, f'Telegram vaqtinchalik kutishni talab qildi. {int(seconds)} soniyadan keyin qayta urinib ko‘ring.')
        name=type(exc).__name__
        friendly={
          'PhoneNumberInvalidError':'Telefon raqami Telegram formatiga mos emas. Mamlakat kodi bilan, masalan +12025550123 ko‘rinishida tekshiring.',
          'PhoneNumberBannedError':'Bu telefon raqami Telegram tomonidan bloklangan; ilova buni chetlab o‘ta olmaydi.',
          'PhoneNumberFloodError':'Bu raqamdan juda ko‘p login kodi so‘ralgan. Telegram ko‘rsatgan vaqt tugagach qayta urinib ko‘ring.',
          'PhonePasswordFloodError':'Bu raqam uchun login urinishlari vaqtincha cheklangan. Telegram belgilagan muddatni kuting.',
          'PhoneNumberAppSignupForbiddenError':'Telegram bu akkauntga ushbu ilovadan login/ro‘yxatdan o‘tishga ruxsat bermadi.',
          'PhoneCodeInvalidError':'Tasdiqlash kodi noto‘g‘ri. Eng oxirgi yuborilgan kodni kiriting.',
          'PhoneCodeEmptyError':'Tasdiqlash kodini kiriting.',
          'PhoneCodeExpiredError':'Tasdiqlash kodi muddati tugagan. Taymer tugagach yangi kod so‘rang.',
          'SendCodeUnavailableError':'Telegram ushbu raqam uchun boshqa yuborish usulini bermadi. Mavjud Telegram qurilmangizni tekshiring yoki keyinroq qayta urinib ko‘ring.',
          'ApiIdInvalidError':'TG_API_ID noto‘g‘ri. my.telegram.org dagi ilova ma’lumotlarini tekshiring.',
          'ApiIdPublishedFloodError':'TG_API_ID ochiq joyga tarqalgan yoki bloklangan. Yangi API ma’lumotlari talab qilinishi mumkin.',
          'SmsCodeCreateFailedError':'Telegram hozir SMS kod yarata olmadi. Telegram tanlagan boshqa tasdiqlash kanalini kuting.',
          'UpdateAppToLoginError':'Telegram login oqimini yangilashni talab qilmoqda. Telethon versiyasini moslashtirish kerak.',
          'PasswordHashInvalidError':'Ikki bosqichli himoya paroli noto‘g‘ri.',
          'AuthKeyUnregisteredError':'Telegram autentifikatsiya sessiyasi yaroqsiz. Qayta urinib ko‘ring.'
        }
        return HTTPException(400, friendly.get(name, f'Telegram xatosi: {str(exc)[:180]}'))
    log.exception('API error')
    return HTTPException(500, 'Ichki xatolik. Server logini tekshiring.')

async def current_user(request: Request, x_telegram_init_data: str = Header(default='')):
    try:
        u = validate_webapp_init_data(x_telegram_init_data)
    except Exception as e:
        raise HTTPException(401, str(e))
    uid = int(u['id'])
    db.register_user(uid, u.get('username'), u.get('first_name'))
    user = db.get_user(uid)

    # Campaign/premium and account-link setup remain reachable so a user can
    # satisfy the gate, prepare their Telegram session, or upgrade. Linking an
    # account does not unlock operations: every operational endpoint remains gated
    # (not merely hidden in the UI), closing the old direct-API bypass.
    path = request.url.path
    gate_management_paths = (
        # Only the minimum controls needed to satisfy or change the gate remain
        # accessible before membership: identity, Auto-sub, connection and gate check.
        '/api/me', '/api/auto-subscribe', '/api/mandatory-gate/check', '/api/connect-ticket',
        # Billing/upgrade endpoints remain reachable so a user may resolve the gate via Premium.
        '/api/premium', '/api/premium/buy', '/api/premium/buy-with-balance',
        '/api/payments', '/api/transactions', '/api/promo/redeem',
    )
    is_gate_setup_path = path in gate_management_paths
    is_admin = uid in ADMIN_IDS
    is_premium = db.user_is_premium(user)
    if not (is_admin or is_premium or is_gate_setup_path):
        gate = await campaign_service.ensure_mandatory_group_access(bot, uid)
        if not gate.get('allowed'):
            campaign = gate.get('campaign') or {}
            username = str(campaign.get('chat_username') or '').lstrip('@')
            group_url = f'https://t.me/{username}' if username else None
            auto_sub_settings = db.get_auto_sub_settings(uid)
            account_connected = bool(db.one('SELECT telegram_id FROM accounts WHERE telegram_id=?', (uid,)))
            raise HTTPException(403, detail={
                'code': 'MANDATORY_GROUP_REQUIRED',
                'reason': gate.get('reason', 'mandatory_group_required'),
                'auto_subscribe': bool(auto_sub_settings.get('auto_subscribe')),
                'account_connected': account_connected,
                'message': ('Botdan foydalanish uchun majburiy guruhga a’zo bo‘lish shart. '
                            'Guruhga qo‘shiling va obunani tekshiring.' if campaign else
                            'Telegram hozir majburiy guruh a’zoligini tasdiqlay olmadi. Asosiy funksiyalar xavfsizlik uchun vaqtincha yopiq. '
                            'Profil → Auto-obuna bo‘limidan sozlamani tekshiring yoki keyin qayta urinib ko‘ring.'),
                'campaign': ({'id': int(campaign.get('id') or 0), 'name': campaign.get('name'),
                              'chat_title': campaign.get('chat_title'), 'chat_username': campaign.get('chat_username'),
                              'url': group_url, 'status': campaign.get('status')} if campaign else None),
                'error': gate.get('error'),
            })
    return user

async def admin_user(user=Depends(current_user)):
    if int(user['telegram_id']) not in ADMIN_IDS:
        raise HTTPException(403, 'Admin huquqi kerak.')
    return user

def ensure_owner(table: str, item_id: int, owner: int):
    row = db.one(f'SELECT * FROM {table} WHERE id=? AND telegram_id=?', (item_id, owner))
    if not row:
        raise HTTPException(404, 'Ma’lumot topilmadi yoki sizga tegishli emas.')
    return row

def require_connected_account(user: dict):
    uid = int(user['telegram_id'])
    if not db.one('SELECT telegram_id FROM accounts WHERE telegram_id=?', (uid,)):
        raise HTTPException(409, 'ACCOUNT_REQUIRED: Bu amal uchun Telegram akkauntingiz ulangan bo‘lishi kerak. Profil menyusidan akkauntni ulang.')
    return user


def fallback_group_link(group_id: int, message_id: int | None = None):
    raw = str(int(group_id))
    # Official private-message URLs require both the supergroup/channel ID and
    # an actual message ID. Never manufacture a link to an unknown message.
    if raw.startswith('-100') and raw[4:].isdigit() and message_id:
        return f"https://t.me/c/{raw[4:]}/{int(message_id)}"
    return None


def plan_limits(user: dict):
    premium = db.user_is_premium(user)
    suffix = 'premium' if premium else 'free'
    return {
      'premium': premium,
      'max_group_sets': int(db.setting(f'{suffix}_max_group_sets', 10 if premium else 3)),
      'max_groups_per_set': int(db.setting(f'{suffix}_max_groups_per_set', 20 if premium else 5)),
      'max_text_sets': int(db.setting(f'{suffix}_max_text_sets', 15 if premium else 3)),
      'max_ad_templates': int(db.setting(f'{suffix}_max_ad_templates', 3 if premium else 1)),
      'max_messages_per_text': int(db.setting(f'{suffix}_max_messages_per_text', 5 if premium else 1)),
      'max_processes': int(db.setting(f'{suffix}_max_processes', 3 if premium else 1)),
      'free_cycle_minutes': int(db.setting('free_cycle_minutes',30)),
      'free_group_delay_seconds': int(db.setting('free_group_delay_seconds',30)),
      'allowed_types': db.setting(f'{suffix}_allowed_types', ['text']),
      'auto_remove_default': int(db.setting('premium_auto_remove_default',1)) if premium else 0,
      'reply_available': bool(premium and db.setting('premium_reply_enabled',1)),
      'final_ad_optional': bool(premium and db.setting('premium_final_ad_optional',1)),
      'cycle_red_max': int(db.setting('cycle_red_max',2)), 'cycle_yellow_max': int(db.setting('cycle_yellow_max',15)),
      'group_red_max': int(db.setting('group_red_max',10)), 'group_yellow_max': int(db.setting('group_yellow_max',30)),
    }

def serialize_process(p: dict):
    counts = db.one('SELECT COUNT(*) AS total, SUM(CASE WHEN state=\'sent\' THEN 1 ELSE 0 END) AS sent, SUM(CASE WHEN state=\'failed\' THEN 1 ELSE 0 END) AS failed, SUM(CASE WHEN state=\'unknown\' THEN 1 ELSE 0 END) AS unknown FROM deliveries WHERE process_id=?', (p['id'],)) or {}
    p.update({k:int(counts.get(k) or 0) for k in ('total','sent','failed','unknown')})
    issue=db.one("SELECT group_id,group_title,group_link,error,state FROM deliveries WHERE process_id=? AND state IN ('failed','unknown') ORDER BY updated_at DESC LIMIT 1",(p['id'],))
    p['last_issue']=issue or None
    if issue and not issue.get('group_link'):
        issue['group_link']=fallback_group_link(int(issue['group_id']),None)
    return p

@app.get('/', response_class=HTMLResponse)
async def index():
    # Do not let Telegram's WebView or an intermediary keep an old auth bootstrap.
    return HTMLResponse(
        (STATIC / 'index.html').read_text(encoding='utf-8'),
        headers={
            'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
            'Pragma': 'no-cache',
            'Expires': '0',
            'Referrer-Policy': 'no-referrer',
        },
    )

@app.get('/connect', response_class=HTMLResponse)
async def connect_page():
    return HTMLResponse((STATIC / 'connect.html').read_text(encoding='utf-8'), headers={'Cache-Control':'no-store, max-age=0','Pragma':'no-cache','Referrer-Policy':'no-referrer'})

@app.get('/health')
async def health():
    return {'ok': True, 'service': 'reklama-manager', 'time': int(time.time())}

# Independent MTProto login page API. OTP and 2FA are never collected in the bot chat.
@app.post('/api/login/qr/start')
async def login_qr_start(data: TicketModel, response: Response):
    owner = ticket_owner(data.ticket)
    if not owner:
        raise HTTPException(400, 'Login havolasi yaroqsiz yoki muddati tugagan. Botdan yangi havola oling.')
    response.headers['Cache-Control'] = 'no-store, no-cache, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    try:
        # The QR contains a short-lived Telegram authorization token. Never log it.
        result = await login_manager.start_qr(data.ticket)
        log.info('MTProto QR login started owner=%s', owner)
        return result
    except Exception as e:
        log.exception('MTProto QR login start failed owner=%s error_type=%s', owner, type(e).__name__)
        raise http_error(e)

@app.post('/api/login/qr/cancel')
async def login_qr_cancel(data: TicketModel, response: Response):
    owner = ticket_owner(data.ticket)
    if not owner:
        raise HTTPException(400, 'Login havolasi yaroqsiz yoki muddati tugagan. Botdan yangi havola oling.')
    response.headers['Cache-Control'] = 'no-store, no-cache, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    try:
        return await login_manager.cancel_qr(data.ticket)
    except Exception as e:
        raise http_error(e)

@app.post('/api/login/qr/status')
async def login_qr_status(data: TicketModel, response: Response):
    ticket = data.ticket
    owner = ticket_owner(ticket)
    if not owner:
        raise HTTPException(400, 'Login havolasi yaroqsiz yoki muddati tugagan. Botdan yangi havola oling.')
    response.headers['Cache-Control'] = 'no-store, no-cache, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    try:
        return login_manager.qr_status(ticket)
    except Exception as e:
        raise http_error(e)

@app.post('/api/login/qr/refresh')
async def login_qr_refresh(data: TicketModel, response: Response):
    owner = ticket_owner(data.ticket)
    if not owner:
        raise HTTPException(400, 'Login havolasi yaroqsiz yoki muddati tugagan. Botdan yangi havola oling.')
    response.headers['Cache-Control'] = 'no-store, no-cache, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    try:
        return await login_manager.refresh_qr(data.ticket)
    except Exception as e:
        raise http_error(e)

@app.post('/api/login/start')
async def login_start(data: LoginStart, request: Request):
    started = time.monotonic()
    # Never log the full login ticket, phone number, code or 2FA secret.
    ticket_tag = __import__('hashlib').sha256(data.ticket.encode()).hexdigest()[:10]
    log.info('MTProto login start received host=%s origin=%s ticket_tag=%s phone_last2=%s',
             request.headers.get('host',''), request.headers.get('origin',''), ticket_tag,
             ''.join(ch for ch in data.phone if ch.isdigit())[-2:])
    try:
        result = await login_manager.start(data.ticket, data.phone, telegram_only=data.telegram_only)
        log.info('MTProto login start completed ticket_tag=%s duration_ms=%d sent_type=%s',
                 ticket_tag, int((time.monotonic()-started)*1000), result.get('sent_type',''))
        return result
    except Exception as e:
        log.exception('MTProto login start failed ticket_tag=%s duration_ms=%d error_type=%s',
                      ticket_tag, int((time.monotonic()-started)*1000), type(e).__name__)
        raise http_error(e)

@app.post('/api/login/verify-code')
async def login_verify_code(data: LoginCode):
    try: return await login_manager.verify_code(data.ticket, data.code)
    except Exception as e: raise http_error(e)

@app.post('/api/login/verify-password')
async def login_verify_password(data: LoginPassword):
    try: return await login_manager.verify_password(data.ticket, data.password)
    except Exception as e: raise http_error(e)

@app.post('/api/login/finish')
async def login_finish(data: LoginFinish):
    try:
        owner=ticket_owner(data.ticket)
        if not owner: raise ValueError('Login havolasi yaroqsiz yoki muddati tugagan.')
        await process_manager.stop_user(owner,'Telegram akkaunt qayta ulanmoqda')
        try:
            await auto_clock_service.service.disable(owner)
        except Exception:
            log.exception('Auto Clock restore before account relink failed for user %s', owner)
        old_revoked=await client_pool.logout(owner) if db.one('SELECT telegram_id FROM accounts WHERE telegram_id=?',(owner,)) else True
        result=await login_manager.finish(data.ticket,data.pin)
        result['previous_session_revoked']=old_revoked
        username=BOT_USERNAME
        if not username:
            try:
                bot_identity=await bot.get_me()
                username=bot_identity.username or ''
            except Exception:
                username=''
        result['return_url']=f'https://t.me/{username}?start=account_connected' if username else ''
        return result
    except Exception as e: raise http_error(e)

@app.post('/api/login/resend')
async def login_resend(data: TicketModel):
    try: return await login_manager.resend(data.ticket)
    except Exception as e: raise http_error(e)

@app.post('/api/login/cancel')
async def login_cancel(data: TicketModel):
    try: return await login_manager.cancel(data.ticket)
    except Exception as e: raise http_error(e)

@app.get('/api/me')
async def me(user=Depends(current_user)):
    account = db.one('SELECT tg_user_id,tg_username,phone_last4,connected_at FROM accounts WHERE telegram_id=?', (user['telegram_id'],))
    admin_username = ADMIN_USERNAME
    if not admin_username:
        for admin_id in sorted(ADMIN_IDS):
            admin_row = db.one('SELECT username FROM users WHERE telegram_id=?', (admin_id,)) or {}
            candidate = str(admin_row.get('username') or '').strip().lstrip('@')
            if candidate:
                admin_username = candidate
                break
    promo_contact_url = f'https://t.me/{admin_username}' if admin_username else None
    return {'user':user,'account':account,'limits':plan_limits(user),'admin':int(user['telegram_id']) in ADMIN_IDS,
            'currency_name':str(db.setting('currency_name','kredit')),'promo_contact_url':promo_contact_url,
            'admin_contact_ready': bool(admin_username), 'admin_username': admin_username or None, 'bot_username': BOT_USERNAME or None,
            'auto_subscribe': db.get_auto_sub_settings(int(user['telegram_id'])),
            'missions_badge': (len(__import__('app.missions', fromlist=['list_available_missions']).list_available_missions(int(user['telegram_id']))) if db.user_is_premium(user) else 0)}


async def resolve_bot_username() -> str:
    global BOT_USERNAME
    if BOT_USERNAME:
        auto_clock_service.service.bot_username = BOT_USERNAME
        return BOT_USERNAME
    try:
        identity = await asyncio.wait_for(bot.get_me(), timeout=15)
        BOT_USERNAME = str(getattr(identity, 'username', '') or '').lstrip('@')
        if BOT_USERNAME:
            auto_clock_service.service.bot_username = BOT_USERNAME
    except Exception as exc:
        log.warning('Bot username resolution for Auto Clock failed: %s', type(exc).__name__)
    return BOT_USERNAME


auto_clock_service.service.bot_username_provider = resolve_bot_username


@app.get('/api/auto-clock')
async def auto_clock_get(user=Depends(current_user)):
    uid = int(user['telegram_id'])
    result = auto_clock_service.service.status(uid)
    # Status retrieval must stay fast. The background worker resolves BOT_USERNAME
    # if startup could not populate it; no Telegram getMe call is needed here.
    result['bot_username'] = auto_clock_service.service.bot_username or BOT_USERNAME
    return result


@app.put('/api/auto-clock')
async def auto_clock_put(data: AutoClockPatch, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    # Do not call Telegram getMe in the toggle request; cached username is enough.
    # If unavailable, the Auto Clock background worker resolves it asynchronously.
    username = auto_clock_service.service.bot_username or BOT_USERNAME
    try:
        return await auto_clock_service.service.configure(
            uid, enabled=data.enabled, font_style=data.font_style,
            time_format=data.time_format, timezone=data.timezone,
            bot_username=username,
        )
    except auto_clock_service.AutoClockError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        log.exception('Auto Clock update failed for user %s', uid)
        raise http_error(exc)


@app.get('/api/auto-subscribe')
async def auto_subscribe_get(user=Depends(current_user)):
    uid = int(user['telegram_id'])
    settings = db.get_auto_sub_settings(uid)
    connected = bool(db.one('SELECT 1 FROM accounts WHERE telegram_id=?', (uid,)))
    return {'ok': True, 'connected': connected, **settings}

@app.put('/api/auto-subscribe')
async def auto_subscribe_put(data: AutoSubscribePatch, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    settings = db.update_auto_sub_settings(
        uid,
        auto_subscribe=data.auto_subscribe,
        auto_archive=data.auto_archive,
        auto_mute=data.auto_mute,
    )
    connected = bool(db.one('SELECT 1 FROM accounts WHERE telegram_id=?', (uid,)))
    # Enabling Auto-obuna should take effect immediately for a member who has
    # already left a campaign group; do not make them wait for the scheduler.
    if data.auto_subscribe is True:
        db.execute(
            "UPDATE subscriber_campaign_members SET auto_join_blocked=0,auto_rejoin_retry_after=0,auto_rejoin_last_error='' "
            "WHERE telegram_user_id=? AND is_active=0",
            (uid,),
        )
        try:
            await campaign_service.process_auto_subscribe_queue(bot, now=int(time.time()), limit=4)
        except Exception:
            log.exception('Immediate Auto-obuna queue failed for user %s', uid)
    return {'ok': True, 'connected': connected, **settings}

_account_verify_cache: dict[int, tuple[float, dict]] = {}

@app.get('/api/account/status')
async def account_status(user=Depends(current_user), force: bool = False):
    """Verify that the stored MTProto session is still authorized by Telegram (cached 30s for speed)."""
    uid = int(user['telegram_id'])
    account = db.one('SELECT tg_user_id,tg_username,phone_last4,connected_at FROM accounts WHERE telegram_id=?', (uid,))
    if not account:
        _account_verify_cache.pop(uid, None)
        return {'connected': False, 'verified': True, 'account': None}
    cached = _account_verify_cache.get(uid)
    if not force and cached and (time.monotonic() - cached[0]) < 30.0:
        return {**cached[1], 'account': account}
    try:
        client = await client_pool.get(uid)
        await client.get_me()
        fresh = db.one('SELECT tg_user_id,tg_username,phone_last4,connected_at FROM accounts WHERE telegram_id=?', (uid,))
        if not fresh:
            return {'connected': False, 'verified': True, 'account': None}
        res = {'connected': True, 'verified': True, 'account': fresh}
        _account_verify_cache[uid] = (time.monotonic(), res)
        return res
    except ValueError as exc:
        message = str(exc).lower()
        if 'sessiyasi yaroqsiz' not in message and 'akkaunt ulanmagan' not in message:
            # A missing/incorrect APP_MASTER_KEY or Telegram API configuration is
            # not evidence that Telegram revoked the user's session.
            log.warning('MTProto verification configuration/session decode issue for user %s', uid)
            return {'connected': True, 'verified': False, 'temporary_error': True, 'account': account}
        # ClientPool removes an unauthorized/revoked stored session. Stop dependent
        # jobs as well, so they cannot keep retrying with an invalid authorization.
        await process_manager.stop_user(uid, 'Telegram akkaunt sessiyasi yaroqsiz bo‘ldi')
        await client_pool.close(uid)
        db.execute('DELETE FROM accounts WHERE telegram_id=?', (uid,))
        return {'connected': False, 'verified': True, 'account': None}
    except Exception as exc:
        # Network interruptions do not mean that the Telegram session is revoked.
        log.warning('Could not verify MTProto session for user %s: %s', uid, type(exc).__name__)
        return {'connected': True, 'verified': False, 'temporary_error': True, 'account': account}


@app.post('/api/connect-ticket')
async def new_connect_ticket(user=Depends(current_user)):
    if not TG_API_ID or not TG_API_HASH:
        raise HTTPException(503, 'Telegram akkaunt ulash sozlanmagan: .env faylida TG_API_ID va TG_API_HASH qiymatlarini kiriting, keyin serverni qayta ishga tushiring.')
    # Return a same-origin path instead of trusting a possibly stale APP_URL.
    # The Web App resolves it against its current HTTPS origin (including a
    # Cloudflare quick-tunnel hostname), then opens the dedicated login page.
    ticket = create_login_ticket(int(user['telegram_id']))
    return {'ticket': ticket, 'url': f'/connect#{ticket}', 'expires_in': 900}

class PinCheck(BaseModel):
    pin: str

@app.post('/api/account/verify-pin')
async def verify_account_pin(data: PinCheck, user=Depends(current_user)):
    uid=int(user['telegram_id']); now=int(time.time())
    acc=db.one('SELECT * FROM accounts WHERE telegram_id=?',(uid,))
    if not acc: raise HTTPException(404,'Akkaunt ulanmagan.')
    limit=db.one('SELECT * FROM pin_login_limits WHERE telegram_id=?',(uid,))
    if limit and int(limit['blocked_until'])>now:
        raise HTTPException(429,f'PIN tekshirish vaqtincha bloklangan. {int(limit["blocked_until"])-now} soniya kuting.')
    ok=verify_pin(acc,data.pin)
    if ok:
        db.execute('DELETE FROM pin_login_limits WHERE telegram_id=?',(uid,))
        return {'ok':True}
    if not limit or now-int(limit['window_started'])>900:
        db.execute('''INSERT INTO pin_login_limits(telegram_id,failed_count,window_started,blocked_until) VALUES(?,?,?,0)
                      ON CONFLICT(telegram_id) DO UPDATE SET failed_count=1,window_started=excluded.window_started,blocked_until=0''',(uid,1,now))
        count=1
    else:
        count=int(limit['failed_count'])+1
        blocked=now+900 if count>=5 else 0
        db.execute('UPDATE pin_login_limits SET failed_count=?,blocked_until=? WHERE telegram_id=?',(count,blocked,uid))
    if count>=5:
        raise HTTPException(429,'PIN 5 marta noto‘g‘ri kiritildi. 15 daqiqadan keyin qayta urinib ko‘ring.')
    return {'ok':False,'attempts_left':5-count}

@app.get('/api/dm')
async def dm_dashboard(user=Depends(current_user)):
    result = dm_service.dashboard(int(user['telegram_id']))
    result['timezone'] = 'Asia/Tashkent'
    return result

@app.post('/api/dm/trial/start')
async def dm_trial_start(user=Depends(current_user)):
    try:
        return {'ok': True, 'plan': dm_service.start_trial(int(user['telegram_id']))}
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@app.put('/api/dm/settings')
async def dm_settings_update(data: DMSettingsPatch, user=Depends(current_user)):
    owner_id = int(user['telegram_id'])
    try:
        saved = dm_service.update_settings(owner_id, data.model_dump(exclude_unset=True))
        if data.personal_enabled is not None:
            try:
                await dm_service.personal_userbot_supervisor.sync(owner_id)
            except Exception as exc:
                if data.personal_enabled:
                    dm_service.update_settings(owner_id, {'personal_enabled': False})
                    raise HTTPException(409, f'Telegram userbot sessiyasiga ulanish muvaffaqiyatsiz: {type(exc).__name__}: {str(exc)[:180]}')
                raise
        return {'ok': True, 'settings': saved, 'userbot_ready': dm_service.personal_userbot_supervisor.is_attached(owner_id)}
    except ValueError as exc:
        message = str(exc)
        if message.startswith('ACCOUNT_REQUIRED:') or message.startswith('DM_PLAN_REQUIRED:'):
            raise HTTPException(409, message.split(':', 1)[1].strip())
        raise HTTPException(400, message)

@app.post('/api/dm/test')
async def dm_test(data: DMTestModel, user=Depends(current_user)):
    owner_id = int(user['telegram_id'])
    settings = dm_service.ensure_settings(owner_id)
    if data.kind == 'personal':
        text_value, rule_id, match_reason = dm_service.select_personal_reply(
            owner_id, data.sample_text, settings
        )
        prefix = 'personal'
    else:
        text_value = str(settings.get('group_reply_text') or '').strip() or None
        rule_id, match_reason = None, 'group_default'
        prefix = 'group_reply'
    return {
        'ok': True,
        'simulation': True,
        # A rule need not match for the system to reply: greeting, schedule,
        # and the single standard fallback are valid reply sources.
        'matched': bool(rule_id),
        'rule_matched': bool(rule_id),
        'will_reply': bool(text_value),
        'reply_source': match_reason,
        'kind': data.kind,
        'incoming': data.sample_text,
        'reply': text_value or '',
        'rule_id': rule_id,
        'match_reason': match_reason,
        'match_reason_label': (
            'Tayyor salomlashuv kalit so‘zi topildi' if match_reason.startswith('builtin_greeting:') else
            'Foydalanuvchi kalit-so‘z qoidasi mos keldi' if match_reason.startswith('custom_rule:') else
            dm_service.DM_REASON_LABELS.get(match_reason, 'Standart javob tanlandi' if match_reason == 'fallback_default' else 'Mos javob tanlandi')
        ),
        'reply_as_reply': bool(settings.get(f'{prefix}_reply_to', 0)),
        'delay_min': int(settings.get(f'{prefix}_delay_min', 1)),
        'delay_max': int(settings.get(f'{prefix}_delay_max', 3)),
        'message': 'Sinov rejimi: Telegramga haqiqiy xabar yuborilmadi.',
    }

@app.get('/api/dm/rules')
async def dm_rules_list(user=Depends(current_user)):
    owner_id = int(user['telegram_id'])
    return {'items': dm_service.list_reply_rules(owner_id), 'plan': dm_service.plan_info(owner_id)}

@app.post('/api/dm/rules')
async def dm_rules_create(data: DMReplyRuleCreate, user=Depends(current_user)):
    try:
        item = dm_service.create_reply_rule(int(user['telegram_id']), data.model_dump())
        return {'ok': True, 'item': item}
    except ValueError as exc:
        raise HTTPException(409 if 'tarifida' in str(exc) or 'allaqachon' in str(exc) else 400, str(exc))

@app.patch('/api/dm/rules/{rule_id}')
async def dm_rules_update(rule_id: int, data: DMReplyRulePatch, user=Depends(current_user)):
    try:
        item = dm_service.update_reply_rule(int(user['telegram_id']), int(rule_id), data.model_dump(exclude_unset=True))
        return {'ok': True, 'item': item}
    except ValueError as exc:
        raise HTTPException(404 if 'topilmadi' in str(exc) else 400, str(exc))

@app.delete('/api/dm/rules/{rule_id}')
async def dm_rules_delete(rule_id: int, user=Depends(current_user)):
    ok = dm_service.delete_reply_rule(int(user['telegram_id']), int(rule_id))
    if not ok:
        raise HTTPException(404, 'DM qoidasi topilmadi yoki boshqa profilga tegishli.')
    return {'ok': True}

@app.get('/api/dm/logs')
async def dm_logs(limit: int = Query(default=20, ge=1, le=100), user=Depends(current_user)):
    return {'items': dm_service.recent_logs(int(user['telegram_id']), limit)}

@app.get('/api/dm/chats')
async def dm_chats(limit: int = Query(default=30, ge=1, le=100), user=Depends(current_user)):
    return {'items': dm_service.recent_chats(int(user['telegram_id']), limit)}

@app.post('/api/dm/chats/{account_user_id}/{chat_id}/state')
async def dm_chat_state(account_user_id: int, chat_id: int, data: DMChatStateModel, user=Depends(current_user)):
    try:
        state = dm_service.update_chat_state(int(user['telegram_id']), account_user_id, chat_id, data.action, data.minutes)
        return {'ok': True, 'state': state}
    except Exception as exc:
        raise http_error(exc)

@app.get('/api/notifications')
async def notifications_list(unread_only: bool = False, limit: int = Query(default=40, ge=1, le=100), user=Depends(current_user)):
    uid = int(user['telegram_id'])
    return {
        'items': db.list_notifications(uid, limit, unread_only),
        'unread_count': db.unread_notification_count(uid),
    }


@app.post('/api/notifications/read-all')
async def notifications_read_all(user=Depends(current_user)):
    count = db.mark_all_notifications_read(int(user['telegram_id']))
    return {'ok': True, 'marked': count, 'unread_count': 0}


@app.post('/api/notifications/{notification_id}/read')
async def notifications_read_one(notification_id: int, user=Depends(current_user)):
    ok = db.mark_notification_read(int(user['telegram_id']), notification_id)
    if not ok:
        raise HTTPException(404, 'Bildirishnoma topilmadi yoki sizga tegishli emas.')
    return {'ok': True, 'unread_count': db.unread_notification_count(int(user['telegram_id']))}


@app.get('/api/groups/telegram')
async def telegram_groups(user=Depends(current_user)):
    """Return dialogs the linked account can actually message: groups, channels and started bots."""
    require_connected_account(user)
    try:
        client = await client_pool.get(int(user['telegram_id']))
        result = []
        async for d in client.iter_dialogs():
            ent = d.entity
            is_bot = bool(getattr(ent, 'bot', False))
            is_group = bool(getattr(d, 'is_group', False) or getattr(ent, 'megagroup', False))
            is_channel = bool(getattr(ent, 'broadcast', False) and not getattr(ent, 'megagroup', False))
            if not (is_bot or is_group or is_channel):
                continue
            kind = 'bot' if is_bot else ('channel' if is_channel else ('supergroup' if getattr(ent,'megagroup',False) else 'group'))
            username = str(getattr(ent, 'username', '') or '').strip()
            link = f'https://t.me/{username}' if username else None
            result.append({'id':int(d.id),'title':d.name or str(d.id),'kind':kind,'username':username or None,'link':link})
        result.sort(key=lambda x: (x['kind'] == 'bot', x['title'].casefold()))
        return {'groups':result}
    except Exception as e:
        raise http_error(e)

@app.post('/api/groups/resolve')
async def resolve_group_source(data: GroupResolve, user=Depends(current_user)):
    """Resolve a public group/channel link, or an already-started bot dialog."""
    require_connected_account(user)
    try:
        from telethon.tl.functions.messages import CheckChatInviteRequest
        from telethon.tl.types import ChatInviteAlready
        from telethon import utils
        from urllib.parse import urlparse
        client = await client_pool.get(int(user['telegram_id']))
        raw = data.value.strip()
        if data.source == 'link':
            if '://' not in raw and not raw.startswith('@'):
                raw = 'https://' + raw
            parsed = urlparse(raw if not raw.startswith('@') else 'https://t.me/' + raw[1:])
            host = (parsed.hostname or '').lower()
            parts = [x for x in parsed.path.split('/') if x]
            if host not in {'t.me','www.t.me','telegram.me','www.telegram.me'}:
                raise HTTPException(400, 'Faqat Telegram t.me havolasini kiriting.')
            if parts and parts[0] == 's': parts = parts[1:]
            if parts and (parts[0].startswith('+') or parts[0] == 'joinchat'):
                invite_hash = parts[0][1:] if parts[0].startswith('+') else (parts[1] if len(parts)>1 else '')
                if not invite_hash:
                    raise HTTPException(400, 'Yopiq guruh havolasi noto‘g‘ri.')
                checked = await client(CheckChatInviteRequest(invite_hash))
                if not isinstance(checked, ChatInviteAlready):
                    raise HTTPException(409, 'Bu yopiq guruhga hali a’zo emassiz. Avval Telegram orqali o‘zingiz qo‘shiling, keyin havolani qayta tekshiring.')
                entity = checked.chat
            else:
                target = _parse_public_telegram_target(raw)
                entity = await client.get_entity(target)
        else:
            username = raw.removeprefix('https://t.me/').removeprefix('http://t.me/').removeprefix('@').strip('/')
            if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{4,31}', username):
                raise HTTPException(400, 'Bot username noto‘g‘ri. Masalan: @qabul_bot.')
            entity = await client.get_entity('@' + username)
            if not bool(getattr(entity, 'bot', False)):
                raise HTTPException(400, 'Bu username Telegram botiga tegishli emas.')
            # The account must have an existing dialog. We never send /start automatically.
            found = False
            async for dialog in client.iter_dialogs():
                if int(dialog.id) == int(getattr(entity, 'id', 0)):
                    found = True
                    break
            if not found:
                raise HTTPException(409, 'Avval Telegram’da ushbu botni ochib Start tugmasini bosing. Shundan keyin bu yerga qayting.')
        entity_id = int(utils.get_peer_id(entity))
        kind = 'bot' if bool(getattr(entity,'bot',False)) else ('channel' if bool(getattr(entity,'broadcast',False)) else ('supergroup' if bool(getattr(entity,'megagroup',False)) else 'group'))
        username = str(getattr(entity,'username','') or '').strip()
        title = str(getattr(entity,'title',None) or getattr(entity,'first_name',None) or username or entity_id)
        return {'ok':True,'group':{'id':entity_id,'title':title,'kind':kind,'username':username or None,'link':f'https://t.me/{username}' if username else None}}
    except HTTPException:
        raise
    except Exception as exc:
        raise http_error(exc)

def _parse_public_telegram_target(raw: str) -> str:
    return campaign_service.parse_public_telegram_target(raw)


async def _campaign_bot_rights(chat_id: int):
    me = await bot.get_me()
    member = await bot.get_chat_member(chat_id, me.id)
    status = getattr(member.status, 'value', member.status)
    if status not in {'administrator', 'creator'}:
        raise HTTPException(403, 'Bot ushbu guruh yoki kanalda administrator emas. Botni admin qiling va qayta urinib ko‘ring.')
    # Membership checks only require the bot to be an administrator. No invite
    # link is created, so Invite Users permission is deliberately not required.
    return member


async def _auto_promote_bot_with_owner_userbot(owner_id: int, target: str, bot_api_chat_id: int, chat_type: str, active_post_enabled: bool):
    """Use the creator's linked MTProto session to promote RM bot, then verify via Bot API."""
    from telethon.tl.functions.channels import InviteToChannelRequest
    client = await asyncio.wait_for(client_pool.get(int(owner_id)), timeout=20)
    entity = await asyncio.wait_for(client.get_entity(target), timeout=15)
    owner = await asyncio.wait_for(client.get_me(), timeout=15)
    permissions = await asyncio.wait_for(client.get_permissions(entity, owner), timeout=15)
    owner_rights = getattr(permissions, 'admin_rights', None)
    is_creator = bool(getattr(permissions, 'is_creator', False))
    is_owner_admin = is_creator or bool(getattr(permissions, 'is_admin', False))
    can_add_admins = bool(getattr(owner_rights, 'add_admins', False))
    if not is_owner_admin:
        raise HTTPException(403, 'Ulangan Telegram akkauntingiz ushbu guruh/kanalda administrator emas. Buyurtma egasi admin bo‘lishi shart.')
    identity = await asyncio.wait_for(bot.get_me(), timeout=15)
    username = str(getattr(identity, 'username', '') or '').strip()
    if not username:
        raise HTTPException(503, 'RM bot username aniqlanmadi; avtomatik administrator tayinlash bajarilmadi.')
    bot_entity = await asyncio.wait_for(client.get_entity('@' + username), timeout=15)
    is_channel = chat_type == 'channel'
    try:
        current_bot_member = await asyncio.wait_for(bot.get_chat_member(int(bot_api_chat_id), int(identity.id)), timeout=15)
        current_status = getattr(current_bot_member.status, 'value', current_bot_member.status)
        current_post_ok = (not (is_channel and active_post_enabled) or current_status == 'creator' or bool(getattr(current_bot_member, 'can_post_messages', False)))
        if current_status in {'administrator', 'creator'} and current_post_ok:
            return current_bot_member
    except Exception:
        pass
    if not (is_creator or can_add_admins):
        raise HTTPException(403, 'Siz admin ekansiz, ammo boshqa administrator tayinlash huquqingiz yo‘q. RM botni avtomatik admin qilish uchun creator yoki add_admins vakolati kerak.')
    try:
        try:
            await asyncio.wait_for(client(InviteToChannelRequest(channel=entity, users=[bot_entity])), timeout=20)
        except Exception as invite_exc:
            # Some admins have add_admins but not invite_users. Try direct promotion;
            # Telegram will decide whether the bot can be added/promoted.
            log.debug('InviteToChannelRequest pre-step did not complete: %s', type(invite_exc).__name__)
        await asyncio.wait_for(client.edit_admin(
            entity, bot_entity, change_info=False,
            post_messages=True if (is_channel and active_post_enabled) else None,
            edit_messages=False, delete_messages=False, ban_users=False,
            invite_users=True, pin_messages=False, add_admins=False,
            anonymous=False, manage_call=False, title='Reklama Manager',
        ), timeout=20)
    except Exception as exc:
        # Already promoted is not a failure; Bot API verification below is authoritative.
        text = str(exc).lower()
        if not any(x in text for x in ('admin rights are not modified', 'user is already an administrator')):
            wait = getattr(exc, 'seconds', None)
            if wait is not None:
                raise HTTPException(429, f'Telegram vaqtinchalik kutishni talab qildi: {int(wait)} soniya. Keyin qayta urinib ko‘ring.') from exc
            raise HTTPException(502, f'Userbot RM botini administrator qila olmadi: {type(exc).__name__}. Telegram huquqlarini tekshiring.') from exc
    try:
        member = await asyncio.wait_for(bot.get_chat_member(int(bot_api_chat_id), int(identity.id)), timeout=15)
    except Exception as exc:
        raise HTTPException(502, f'Botni administrator qilgandan keyin tasdiqlash imkoni bo‘lmadi: {type(exc).__name__}.') from exc
    status = getattr(member.status, 'value', member.status)
    if status not in {'administrator', 'creator'}:
        raise HTTPException(502, 'Userbot admin tayinlashni bajardi, ammo Bot API botning administratorligini tasdiqlamadi. Buyurtma yaratilmagan.')
    if is_channel and active_post_enabled and status != 'creator' and not bool(getattr(member, 'can_post_messages', False)):
        raise HTTPException(403, 'Bot administrator bo‘ldi, lekin faollik posti uchun Post Messages huquqi tasdiqlanmadi.')
    return member


@app.post('/api/mandatory-gate/check')
async def mandatory_gate_check(user=Depends(current_user)):
    uid = int(user['telegram_id'])
    result = await campaign_service.ensure_mandatory_group_access(bot, uid, int(time.time()))
    preference = db.get_auto_sub_settings(uid)
    connected = bool(db.one('SELECT 1 FROM accounts WHERE telegram_id=?', (uid,)))
    campaign = result.get('campaign') or {}
    username = str(campaign.get('chat_username') or '').lstrip('@')
    payload = {'ok': bool(result.get('allowed')), 'allowed': bool(result.get('allowed')),
               'reason': result.get('reason'), 'auto_subscribe': bool(preference.get('auto_subscribe')),
               'account_connected': connected}
    if result.get('allowed'):
        return payload
    payload.update({
        'message': ('Hali majburiy guruhga a’zo emassiz. Avval guruhga qo‘shiling.' if campaign else
                    'Hozir faol majburiy guruh yo‘q. Buyurtmalar bo‘limini oching.'),
        'campaign': ({'id': int(campaign.get('id') or 0), 'name': campaign.get('name'),
                      'chat_title': campaign.get('chat_title'), 'chat_username': campaign.get('chat_username'),
                      'url': f'https://t.me/{username}' if username else None,
                      'status': campaign.get('status')} if campaign else None),
        'error': result.get('error'),
    })
    return payload


@app.get('/api/subscriber-campaigns')
async def subscriber_campaign_list(user=Depends(current_user)):
    uid = int(user['telegram_id'])
    return {'items': campaign_service.campaign_list(uid),
            'capacity': {'active': campaign_service.active_campaign_count(),
                         'maximum': 0}}


@app.get('/api/subscriber-campaigns/quote')
async def subscriber_campaign_quote(target_count: int = Query(default=100, ge=1, le=100000),
                                   retention_days: int = Query(default=0), user=Depends(current_user)):
    try:
        return campaign_service.campaign_quote(target_count, retention_days)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post('/api/subscriber-campaigns')
async def subscriber_campaign_create(data: SubscriberCampaignCreate, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    try:
        name = data.name.strip()
        if len(name) < 2:
            raise ValueError('Buyurtma nomi kamida 2 ta belgidan iborat bo‘lsin.')
        campaign_options = campaign_service.validate_campaign_options(
            data.retention_days, data.active_post_enabled, data.active_post_text, data.active_interval_hours)
        if not data.consent_confirmed:
            raise ValueError('Siz ushbu ommaviy kanal/guruhni boshqarishingiz va a’zolikni tekshirish uchun botdan foydalanishga roziligingizni tasdiqlang.')
        target = _parse_public_telegram_target(data.group_link)
        chat = await bot.get_chat(target)
        chat_type = getattr(chat.type, 'value', chat.type)
        if chat_type not in {'supergroup', 'channel'}:
            raise ValueError('Faqat ommaviy Telegram superguruhi yoki kanalini tanlash mumkin.')
        if not getattr(chat, 'username', None):
            raise ValueError('Guruh yoki kanal ommaviy username bilan ochiq bo‘lishi kerak.')
        # Expired fixed retention contracts are terminal and free their slot.
        campaign_service.active_campaign_count()
        # One target group may have only one live contract; otherwise the same
        # person could be counted twice for two orders in the same chat.
        duplicate = db.one("SELECT id FROM subscriber_campaigns WHERE chat_id=? AND status IN ('active','retaining','queued','paused') LIMIT 1", (int(chat.id),))
        if duplicate:
            raise HTTPException(409, 'Bu kanal/guruh uchun allaqachon faol buyurtma mavjud. Bir guruhda ikki parallel buyurtma ochib, bitta a’zoni ikki marta hisoblash mumkin emas.')
        # Preflight price and balance before changing Telegram admin rights.
        quote = campaign_service.campaign_quote(data.target_count, campaign_options['retention_days'])
        current_balance = int((db.get_user(uid) or {}).get('balance') or 0)
        if data.expected_price is None or int(data.expected_price) != int(quote['price']):
            raise HTTPException(409, f"Buyurtma narxi yangilandi: {quote['price']} kredit. Narxni tekshirib, qayta tasdiqlang.")
        if current_balance < int(quote['price']):
            raise HTTPException(402, f"Balans yetarli emas. Buyurtma narxi {quote['price']} kredit, balansingiz {current_balance} kredit. Avval balansni to‘ldiring.")
        # v17: the linked owner userbot verifies promotion rights and adds RM bot as admin.
        require_connected_account(user)
        await _auto_promote_bot_with_owner_userbot(uid, target, int(chat.id), str(chat_type), bool(data.active_post_enabled))
        count = await bot.get_chat_member_count(int(chat.id))
        now = int(time.time())
        campaign_id, price_info = campaign_service.create_paid_campaign(
            telegram_id=uid, name=name, chat_id=int(chat.id), chat_title=str(chat.title or chat.username),
            chat_username=str(chat.username), chat_type=str(chat_type), baseline_member_count=int(count),
            target_count=int(data.target_count), retention_days=campaign_options['retention_days'],
            active_post_enabled=campaign_options['active_post_enabled'],
            active_post_text=campaign_options['active_post_text'],
            active_interval_hours=campaign_options['active_interval_hours'], now=now,
            expected_price=data.expected_price)
        row = db.one('SELECT * FROM subscriber_campaigns WHERE id=?', (campaign_id,))
        from . import missions as mission_service
        try:
            mission_service.create_mission_for_campaign(campaign_id, float((row or {}).get('price_paid') or price_info.get('price') or 0), now)
        except Exception:
            # Mission is an optional separate module; its failure must not make
            # an already-paid active subscriber order look like a failed create.
            log.exception('Mission mirror creation failed for campaign %s', campaign_id)
        try:
            db.create_notification(uid, 'campaign', 'Buyurtma yaratildi',
                f'{name}: buyurtma darhol faol bo‘ldi. Obunachilar faqat Telegram tasdiqlagan a’zolik bo‘yicha hisoblanadi.',
                action_url=f'https://t.me/{chat.username}', dedupe_key=f'campaign-created:{campaign_id}', created_at=now)
        except Exception:
            log.exception('Campaign creation notification failed for campaign %s', campaign_id)
        return {'ok': True, 'item': campaign_service.serialize_campaign(row), 'price': price_info,
                'balance': round(float((db.get_user(uid) or {}).get('balance') or 0), 2)}
    except HTTPException:
        raise
    except ValueError as exc:
        msg = str(exc)
        if msg.startswith('Narx_OZGARDI:'):
            raise HTTPException(409, f"Buyurtma narxi yangilandi: {msg.split(':',1)[1]} kredit. Narxni tekshirib, qayta tasdiqlang.")
        raise HTTPException(402 if msg.startswith('Balans yetarli emas') else 400, msg)
    except Exception as exc:
        log.warning('subscriber campaign create failed for user %s: %s', uid, type(exc).__name__)
        message = str(exc)
        if 'chat not found' in message.lower():
            message = 'Guruh topilmadi. Username va botning guruhga qo‘shilganini tekshiring.'
        elif 'not enough rights' in message.lower() or 'administrator' in message.lower():
            message = 'Ulangan Telegram akkauntingizning creator/add_admins huquqi va RM botining administratorlik holatini tekshiring.'
        else:
            message = f'Telegram buyurtma tekshiruvi bajarilmadi ({type(exc).__name__}). Bot huquqlari va guruh manzilini tekshiring.'
        raise HTTPException(400, message)


@app.patch('/api/subscriber-campaigns/{campaign_id}')
async def subscriber_campaign_action(campaign_id: int, data: SubscriberCampaignAction, user=Depends(current_user)):
    row = db.one("SELECT * FROM subscriber_campaigns WHERE id=? AND telegram_id=? AND status<>'archived'", (campaign_id, int(user['telegram_id'])))
    if not row:
        raise HTTPException(404, 'Buyurtma topilmadi.')
    now = int(time.time())
    # Finalize the fixed retention deadline before interpreting the requested
    # action. Otherwise a stale `paused` row could be resumed after expiry.
    campaign_service.refresh_campaign_state(campaign_id, now)
    row = db.one("SELECT * FROM subscriber_campaigns WHERE id=? AND telegram_id=? AND status<>'archived'", (campaign_id, int(user['telegram_id'])))
    if not row or row['status'] == 'completed':
        raise HTTPException(409, 'Bu shartnoma yakunlangan. Uni qayta ishga tushirib yoki davom ettirib bo‘lmaydi.')
    try:
        if data.action == 'pause':
            db.execute('DELETE FROM subscriber_gate_pending WHERE campaign_id=?', (campaign_id,))
            db.execute("UPDATE subscriber_campaigns SET status='paused',next_post_at=0,post_lease_until=0,updated_at=? WHERE id=?", (now, campaign_id))
        else:
            require_connected_account(user)
            target = '@' + str(row.get('chat_username') or '').lstrip('@')
            await _auto_promote_bot_with_owner_userbot(int(user['telegram_id']), target, int(row['chat_id']), str(row['chat_type']), bool(row['active_post_enabled']))
            next_status = 'retaining' if int(row.get('retention_started_at') or 0) else 'active'
            next_post = now + int(row['active_interval_hours'])*3600 if row['active_post_enabled'] else 0
            db.execute("UPDATE subscriber_campaigns SET status=?,shortage_since=CASE WHEN active_count<target_count AND shortage_since=0 THEN ? ELSE shortage_since END,next_post_at=?,post_lease_until=0,last_error=NULL,updated_at=? WHERE id=?",
                       (next_status, now, next_post, now, campaign_id))
            campaign_service.refresh_campaign_state(campaign_id, now)
        fresh = db.one('SELECT * FROM subscriber_campaigns WHERE id=?', (campaign_id,))
        return {'ok': True, 'item': campaign_service.serialize_campaign(fresh)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, f'Buyurtma holatini o‘zgartirib bo‘lmadi ({type(exc).__name__}). Bot admin huquqini tekshiring.')


@app.delete('/api/subscriber-campaigns/{campaign_id}')
async def subscriber_campaign_archive(campaign_id: int, user=Depends(current_user)):
    row = db.one("SELECT * FROM subscriber_campaigns WHERE id=? AND telegram_id=? AND status<>'archived'", (campaign_id, int(user['telegram_id'])))
    if not row:
        raise HTTPException(404, 'Buyurtma topilmadi.')
    now = int(time.time())
    db.execute('DELETE FROM subscriber_gate_pending WHERE campaign_id=?', (campaign_id,))
    db.execute("UPDATE subscriber_campaigns SET status='archived',active_post_enabled=0,next_post_at=0,post_lease_until=0,updated_at=? WHERE id=?", (now, campaign_id))
    db.create_notification(int(user['telegram_id']), 'campaign', 'Buyurtma yakunlandi',
        f"{row['name']}: buyurtma qo‘lda arxivlandi. Endi bu buyurtmaga yangi a’zo yig‘ilmaydi.",
        dedupe_key=f'campaign-archived:{campaign_id}', created_at=now)
    return {'ok': True}


@app.get('/api/subscriber-campaigns/{campaign_id}/check')
async def subscriber_campaign_check(campaign_id: int, user=Depends(current_user)):
    row = db.one('SELECT * FROM subscriber_campaigns WHERE id=? AND telegram_id=?', (campaign_id, int(user['telegram_id'])))
    if not row:
        raise HTTPException(404, 'Buyurtma topilmadi yoki sizga tegishli emas.')
    campaign_service.refresh_campaign_state(campaign_id, int(time.time()))
    row = db.one('SELECT * FROM subscriber_campaigns WHERE id=? AND telegram_id=?', (campaign_id, int(user['telegram_id']))) or row
    try:
        me = await bot.get_me()
        bot_member = await bot.get_chat_member(int(row['chat_id']), int(me.id))
        owner_member = await bot.get_chat_member(int(row['chat_id']), int(user['telegram_id']))
        bot_status = getattr(bot_member.status, 'value', bot_member.status)
        owner_status = getattr(owner_member.status, 'value', owner_member.status)
        bot_admin = bot_status in {'administrator', 'creator'}
        owner_admin = owner_status in {'administrator', 'creator'}
        post_rights_ok = (not bool(row['active_post_enabled']) or row['chat_type'] != 'channel' or bot_status == 'creator' or bool(getattr(bot_member, 'can_post_messages', False)))
        fresh = campaign_service.serialize_campaign(row)
        active = bool(fresh.get('recruitment_open'))
        ok = bot_admin and owner_admin and post_rights_ok and row['status'] not in {'error','archived','completed'}
        return {'ok': bool(ok), 'bot_admin': bot_admin, 'bot_status': str(bot_status), 'post_rights_ok': post_rights_ok,
                'owner_admin': owner_admin, 'owner_status': str(owner_status),
                'is_start_gate': bool(active), 'campaign_status': str(row['status']),
                'target': f"https://t.me/{row['chat_username']}" if row.get('chat_username') else None,
                'message': ('Buyurtma tekshiruvi yaxshi. A’zolik faqat foydalanuvchining o‘zi rozilik bilan qo‘shilganda hisoblanadi.' if ok else
                            'Bot adminligi, kanalga post huquqi yoki buyurtma holatini tekshiring.')}
    except HTTPException:
        raise
    except Exception as exc:
        log.warning('subscriber campaign check failed campaign=%s error=%s', campaign_id, type(exc).__name__)
        raise HTTPException(400, f'Tekshiruv bajarilmadi ({type(exc).__name__}). Botning admin holati va maqsadli chatni tekshiring.')


@app.get('/api/subscriber-campaigns/{campaign_id}/stats')
async def subscriber_campaign_statistics(campaign_id: int, user=Depends(current_user)):
    try:
        return campaign_service.campaign_stats(campaign_id, int(user['telegram_id']))
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.get('/api/group-sets')
async def group_sets(user=Depends(current_user)):
    rows = db.all_rows('SELECT * FROM group_sets WHERE telegram_id=? ORDER BY pinned DESC,id DESC', (user['telegram_id'],))
    for r in rows:
        r['groups'] = db.all_rows('SELECT group_id AS id,group_title AS title,group_kind AS kind,group_username AS username,group_link AS link FROM group_set_items WHERE set_id=? ORDER BY id', (r['id'],))
    return {'items':rows}

@app.post('/api/group-sets')
async def group_set_create(data: GroupSetCreate, user=Depends(current_user)):
    require_connected_account(user)
    try:
        if not data.name.strip(): raise ValueError('Guruhlar to‘plami nomi bo‘sh bo‘lmasin.')
        limits = plan_limits(user)
        count = db.one('SELECT COUNT(*) AS n FROM group_sets WHERE telegram_id=?', (user['telegram_id'],))['n']
        if count >= limits['max_group_sets']: raise ValueError(f'Guruhlar to‘plami limiti {limits["max_group_sets"]} ta.')
        # Empty group sets are valid drafts: a saved template may intentionally contain 0 groups.
        # A plan cannot start until at least one real destination is added.
        if len(data.groups) > limits['max_groups_per_set']: raise ValueError(f'Bitta guruhlar to‘plamiga {limits["max_groups_per_set"]} tagacha guruh qo‘shish mumkin.')
        if len({x.id for x in data.groups}) != len(data.groups): raise ValueError('Bir guruhlar to‘plamida bir xil guruh takrorlanmasligi kerak.')
        if any(not g.title.strip() or g.kind not in ('group','supergroup','channel','bot') for g in data.groups):
            raise ValueError('Guruh ma’lumotlari noto‘g‘ri. Ro‘yxatni yangilab qayta urinib ko‘ring.')
        owned = set()
        if data.groups:
            client = await client_pool.get(int(user['telegram_id']))
            async for d in client.iter_dialogs():
                if getattr(d,'is_group',False) or getattr(d.entity,'megagroup',False) or getattr(d.entity,'broadcast',False) or getattr(d.entity,'bot',False): owned.add(int(d.id))
            for g in data.groups:
                if g.id not in owned: raise ValueError(f'{g.title} ulangan akkaunt guruhlari ro‘yxatida topilmadi.')
        now = int(time.time())
        auto_remove = int(bool(data.auto_remove) and limits['premium'])
        gid = db.execute('INSERT INTO group_sets(telegram_id,name,auto_remove,created_at,updated_at) VALUES(?,?,?,?,?)', (user['telegram_id'],data.name.strip(),auto_remove,now,now))
        db.executemany('INSERT INTO group_set_items(set_id,group_id,group_title,group_kind,group_username,group_link,created_at) VALUES(?,?,?,?,?,?,?)',
                        [(gid,g.id,g.title,g.kind,g.username,g.link,now) for g in data.groups])
        return {'ok':True,'id':gid}
    except Exception as e: raise http_error(e)

@app.patch('/api/group-sets/{set_id}')
async def group_set_patch(set_id: int, data: GroupSetPatch, user=Depends(current_user)):
    require_connected_account(user)
    """Validate the complete edit before stopping any active plan or changing data."""
    try:
        row = ensure_owner('group_sets', set_id, int(user['telegram_id']))
        uid = int(user['telegram_id'])
        limits = plan_limits(user)

        new_name = None
        if data.name is not None:
            new_name = data.name.strip()
            if not new_name:
                raise ValueError('Guruhlar to‘plami nomi bo‘sh bo‘lmasin.')

        if len(set(data.remove)) != len(data.remove):
            raise ValueError('O‘chiriladigan guruhlar ro‘yxatida takroriy ID bor.')
        add_ids = [g.id for g in data.add]
        if len(set(add_ids)) != len(add_ids):
            raise ValueError('Qo‘shiladigan guruhlar ro‘yxatida takroriy ID bor.')
        for group in data.add:
            if not group.title.strip() or group.kind not in ('group', 'supergroup', 'channel', 'bot'):
                raise ValueError('Guruh ma’lumotlari noto‘g‘ri. Ro‘yxatni yangilab qayta urinib ko‘ring.')
        if set(add_ids) & set(data.remove):
            raise ValueError('Bir guruhni bir vaqtda ham qo‘shib, ham o‘chirib bo‘lmaydi.')

        existing_rows = db.all_rows(
            'SELECT group_id FROM group_set_items WHERE set_id=?', (set_id,)
        )
        existing_ids = {int(x['group_id']) for x in existing_rows}
        remove_ids = set(data.remove)
        unknown_remove = remove_ids - existing_ids
        if unknown_remove:
            raise ValueError('O‘chiriladigan guruh ushbu to‘plamda topilmadi.')

        new_ids = set(add_ids) - existing_ids
        final_ids = (existing_ids - remove_ids) | set(add_ids)
        # Empty group sets are permitted for draft adverts and templates. Start is blocked until populated.
        if len(final_ids) > limits['max_groups_per_set']:
            raise ValueError(f"Bitta guruhlar to‘plamiga ko‘pi bilan {limits['max_groups_per_set']} ta guruh qo‘shish mumkin.")

        # Only newly added groups need to be checked against the connected account.
        if new_ids:
            client = await client_pool.get(uid)
            owned = set()
            async for dialog in client.iter_dialogs():
                if (getattr(dialog, 'is_group', False) or getattr(dialog.entity, 'megagroup', False)
                    or getattr(dialog.entity, 'broadcast', False) or getattr(dialog.entity, 'bot', False)):
                    owned.add(int(dialog.id))
            for group in data.add:
                if group.id in new_ids and group.id not in owned:
                    raise ValueError(f'{group.title} ulangan akkaunt guruhlari ro‘yxatida topilmadi.')

        can_change_auto_remove = (
            data.auto_remove is not None
            and limits['premium']
            and int(bool(data.auto_remove)) != int(row['auto_remove'])
        )
        effective_change = bool(
            (new_name is not None and new_name != row['name'])
            or remove_ids
            or new_ids
            or can_change_auto_remove
        )
        if not effective_change:
            return {'ok': True, 'changed': False}

        # Stop running plans only after all input/account/limit validation succeeds.
        requires_stop = bool(remove_ids or new_ids or can_change_auto_remove)
        linked = db.all_rows(
            "SELECT id FROM processes WHERE group_set_id=? AND state='running'", (set_id,)
        ) if requires_stop else []
        for process in linked:
            await process_manager.stop(process['id'], 'Guruhlar to‘plami tahrirlanmoqda')

        now = int(time.time())
        with db._lock:
            conn = db._conn()
            try:
                conn.execute('BEGIN IMMEDIATE')
                if new_name is not None:
                    conn.execute('UPDATE group_sets SET name=?,updated_at=? WHERE id=?',
                                 (new_name, now, set_id))
                if can_change_auto_remove:
                    enabled = int(bool(data.auto_remove))
                    conn.execute('UPDATE group_sets SET auto_remove=?,updated_at=? WHERE id=?',
                                 (enabled, now, set_id))
                    conn.execute('UPDATE processes SET auto_remove=? WHERE group_set_id=?',
                                 (enabled, set_id))
                for group_id in remove_ids:
                    conn.execute('DELETE FROM group_set_items WHERE set_id=? AND group_id=?',
                                 (set_id, group_id))
                for group in data.add:
                    if group.id in new_ids:
                        conn.execute(
                            'INSERT INTO group_set_items(set_id,group_id,group_title,group_kind,group_username,group_link,created_at) VALUES(?,?,?,?,?,?,?)',
                            (set_id, group.id, group.title, group.kind, group.username, group.link, now)
                        )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        return {'ok': True, 'changed': True, 'state': 'stopped' if linked else 'unchanged'}
    except Exception as e:
        raise http_error(e)

@app.delete('/api/group-sets/{set_id}')
async def group_set_delete(set_id: int, user=Depends(current_user)):
    ensure_owner('group_sets',set_id,int(user['telegram_id']))
    linked=db.all_rows('SELECT id FROM processes WHERE group_set_id=?',(set_id,))
    if linked: raise HTTPException(409,'Bu guruhlar to‘plami reklama rejalarida ishlatilmoqda. Avval shu rejalarni o‘chiring yoki boshqa to‘plamga o‘tkazing.')
    db.execute('DELETE FROM group_sets WHERE id=?', (set_id,))
    return {'ok':True}

@app.post('/api/group-sets/{set_id}/pin')
async def group_set_pin(set_id: int, user=Depends(current_user)):
    row = ensure_owner('group_sets',set_id,int(user['telegram_id']))
    db.execute('UPDATE group_sets SET pinned=? WHERE id=?', (0 if row['pinned'] else 1,set_id))
    return {'ok':True,'pinned':not bool(row['pinned'])}

@app.get('/api/group-sets/{set_id}/stats')
async def group_set_stats(set_id: int, user=Depends(current_user)):
    ensure_owner('group_sets',set_id,int(user['telegram_id']))
    rows=db.all_rows('''SELECT g.group_id,g.group_title,
        MAX(d.group_link) AS group_link,
        (SELECT d2.error FROM deliveries d2 JOIN processes p2 ON p2.id=d2.process_id
         WHERE p2.group_set_id=g.set_id AND d2.group_id=g.group_id AND d2.state IN ('failed','unknown')
         ORDER BY d2.updated_at DESC,d2.id DESC LIMIT 1) AS last_error,
        SUM(CASE WHEN d.state='sent' THEN 1 ELSE 0 END) AS sent,
        SUM(CASE WHEN d.state='failed' THEN 1 ELSE 0 END) AS failed,
        SUM(CASE WHEN d.state='unknown' THEN 1 ELSE 0 END) AS unknown
        FROM group_set_items g LEFT JOIN processes p ON p.group_set_id=g.set_id
        LEFT JOIN deliveries d ON d.process_id=p.id AND d.group_id=g.group_id
        WHERE g.set_id=? GROUP BY g.group_id,g.group_title ORDER BY g.group_title''',(set_id,))
    return {'items':[{**r,'sent':int(r['sent'] or 0),'failed':int(r['failed'] or 0),'unknown':int(r['unknown'] or 0)} for r in rows]}

@app.get('/api/text-sets')
async def text_sets(user=Depends(current_user)):
    rows = db.all_rows('SELECT * FROM text_sets WHERE telegram_id=? ORDER BY pinned DESC,id DESC', (user['telegram_id'],))
    for r in rows:
        items = db.get_text_items(r['id'])
        r['item_count'] = len(items)
        r['types'] = sorted({x['content_type'] for x in items})
    return {'items':rows}

@app.post('/api/text-sets')
async def text_set_create(data: TextSetCreate, user=Depends(current_user)):
    if not data.name.strip(): raise HTTPException(400,'To‘plam nomi bo‘sh bo‘lmasin.')
    limits = plan_limits(user)
    count = db.one('SELECT COUNT(*) AS n FROM text_sets WHERE telegram_id=?', (user['telegram_id'],))['n']
    if count >= limits['max_text_sets']:
        raise HTTPException(400,f'Xabarlar to‘plami limiti {limits["max_text_sets"]} ta.')
    sid = db.create_text_set(int(user['telegram_id']),data.name.strip())
    if not data.notify_bot:
        db.execute("UPDATE text_sets SET state='empty',collect_mode='text' WHERE id=?", (sid,))
    if data.notify_bot:
        try:
            bot_url = f'https://t.me/{BOT_USERNAME}' if BOT_USERNAME else None
            markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Bot chatini ochish', url=bot_url)]]) if bot_url else None
            await bot.send_message(int(user['telegram_id']), f'«{data.name.strip()}» to‘plami yaratildi. Endi shu chatga reklama xabarlarini ketma-ket yuboring. Birinchi xabardan so‘ng “Tugatdim” tugmasi paydo bo‘ladi.', reply_markup=markup)
        except Exception as e:
            log.warning('Could not notify bot user: %s',e)
    return {'ok':True,'id':sid,'message':'Xabarlar to‘plami yaratildi.','bot_url':f'https://t.me/{BOT_USERNAME}' if BOT_USERNAME else None}

@app.post('/api/text-sets/{set_id}/edit')
async def text_set_edit(set_id: int, user=Depends(current_user)):
    row = ensure_owner('text_sets',set_id,int(user['telegram_id']))
    linked_ids=[x['id'] for x in db.all_rows('SELECT id FROM processes WHERE text_set_id=? AND state=\'running\'',(set_id,))]
    for pid in linked_ids: await process_manager.stop(pid,'Xabarlar to‘plami tahrirlanmoqda')
    old_media_paths = [item.get('file_path') for item in db.get_text_items(set_id) if item.get('file_path')]
    db.execute('DELETE FROM text_items WHERE set_id=?', (set_id,))
    _cleanup_media_if_unreferenced(old_media_paths)
    db.execute("UPDATE text_sets SET state='paused',updated_at=? WHERE telegram_id=? AND state='collecting' AND id<>?", (int(time.time()),int(user['telegram_id']),set_id))
    db.execute("UPDATE text_sets SET state='collecting',collect_mode='text',updated_at=? WHERE id=?", (int(time.time()),set_id))
    await bot.send_message(int(user['telegram_id']), f'«{row["name"]}» to‘plamini tahrirlash boshlandi. Yangi xabarlarni yuboring.')
    return {'ok':True}

@app.post('/api/text-sets/{set_id}/bot-compose')
async def text_set_bot_compose(set_id: int, data: BotComposeRequest, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    row = ensure_owner('text_sets', set_id, uid)
    limits = plan_limits(user)
    if not limits['premium']:
        raise HTTPException(403, 'Botda formatli yozish va Forward xabar Premium tarifida mavjud.')
    items = db.get_text_items(set_id)
    if len(items) >= limits['max_messages_per_text']:
        raise HTTPException(400, f'Tarifingizdagi {limits["max_messages_per_text"]} ta xabar limiti to‘lgan.')
    if data.mode == 'forward':
        prompt = (f'«{row["name"]}» reklamasiga FORWARD xabar qo‘shish rejimi yoqildi.\n\n'
                  'Endi ommaviy kanal yoki guruhdan kerakli postni shu botga Forward qiling. '
                  'Manba posti Telegram’da forward qilishga ochiq bo‘lishi kerak. Oddiy nusxa ko‘chirilgan matn Forward hisoblanmaydi.')
    else:
        prompt = (f'«{row["name"]}» reklamasiga Telegram formatlashini saqlagan holda xabar qo‘shish rejimi yoqildi.\n\n'
                  'Matn, qalin/kursiv format, havola yoki tarifingiz ruxsat bergan media yuboring. '
                  'Har bir qabul qilingan xabardan keyin «Tugatdim» tugmasi chiqadi.')
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='✓ Tugatdim', callback_data=f'finish_text:{set_id}')],
        [InlineKeyboardButton(text='Bekor qilish', callback_data=f'cancel_text:{set_id}')],
    ])
    previous = db.one('SELECT state,collect_mode FROM text_sets WHERE id=? AND telegram_id=?', (set_id, uid)) or {}
    # Pause other collectors transactionally from the user's perspective. If the
    # bot cannot be reached, restore every collector we paused, not only this set.
    previously_collecting = db.all_rows(
        "SELECT id,collect_mode FROM text_sets WHERE telegram_id=? AND state='collecting' AND id<>?",
        (uid, set_id),
    )
    now = int(time.time())
    db.execute("UPDATE text_sets SET state='paused',updated_at=? WHERE telegram_id=? AND state='collecting' AND id<>?", (now, uid, set_id))
    db.execute("UPDATE text_sets SET state='collecting',collect_mode=?,updated_at=? WHERE id=? AND telegram_id=?",
               (data.mode, now, set_id, uid))
    try:
        await bot.send_message(uid, prompt, reply_markup=markup)
    except Exception as exc:
        restore_state = previous.get('state') or ('ready' if items else 'empty')
        db.execute('UPDATE text_sets SET state=?,collect_mode=?,updated_at=? WHERE id=? AND telegram_id=?',
                   (restore_state, previous.get('collect_mode') or 'text', int(time.time()), set_id, uid))
        for paused in previously_collecting:
            db.execute("UPDATE text_sets SET state='collecting',collect_mode=?,updated_at=? WHERE id=? AND telegram_id=?",
                       (paused.get('collect_mode') or 'text', int(time.time()), int(paused['id']), uid))
        raise HTTPException(409, 'Bot chatiga xabar yuborilmadi. Avval Reklama Manager botini Telegram’da ochib /start bosing, keyin qayta urinib ko‘ring.') from exc
    return {'ok': True, 'mode': data.mode, 'bot_url': f'https://t.me/{BOT_USERNAME}' if BOT_USERNAME else None,
            'remaining': limits['max_messages_per_text'] - len(items)}

@app.get('/api/text-sets/{set_id}')
async def text_set_detail(set_id: int, user=Depends(current_user)):
    row = ensure_owner('text_sets',set_id,int(user['telegram_id']))
    return {'item':row,'messages':[{'id':x['id'],'position':x['position'],'type':x['content_type'],'text':x['text'] or '', 'file_name':x['file_name'], 'button_label':x.get('button_label'),'button_url':x.get('button_url'),'parse_mode':x.get('parse_mode') or 'plain', 'is_forward':x.get('content_type') == 'forward'} for x in db.get_text_items(set_id)]}


class QuickTextAdd(BaseModel):
    text: str = Field(min_length=1, max_length=4096)

@app.post('/api/text-sets/{set_id}/quick-text')
async def text_set_quick_text(set_id: int, data: QuickTextAdd, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    ensure_owner('text_sets', set_id, uid)
    body = data.text.strip()
    if not body:
        raise HTTPException(400, 'Xabar matni bo‘sh bo‘lmasin.')
    now = int(time.time())
    pos_row = db.one('SELECT COALESCE(MAX(position),0) AS p FROM text_items WHERE set_id=?', (set_id,)) or {}
    pos = int(pos_row.get('p') or 0) + 1
    db.execute(
        'INSERT INTO text_items(set_id,position,content_type,text,created_at) VALUES(?,?,?,?,?)',
        (set_id, pos, 'text', body, now),
    )
    db.execute("UPDATE text_sets SET state='ready',updated_at=? WHERE id=?", (now, set_id))
    return {'ok': True, 'id': set_id, 'position': pos}


def _validate_button_url(raw: str | None) -> str | None:
    if not raw:
        return None
    from urllib.parse import urlparse
    value = raw.strip()
    parsed = urlparse(value)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(400, 'Knopka havolasi https:// bilan boshlanishi kerak.')
    if len(value) > 500:
        raise HTTPException(400, 'Knopka havolasi juda uzun.')
    return value

async def _stop_text_set_plans(set_id: int, reason: str):
    linked = db.all_rows("SELECT id FROM processes WHERE text_set_id=? AND state='running'", (int(set_id),))
    for row in linked:
        await process_manager.stop(int(row['id']), reason)

@app.post('/api/text-sets/{set_id}/items')
async def text_item_create(set_id: int, data: TextItemCreate, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    ensure_owner('text_sets', set_id, uid)
    limits = plan_limits(user)
    current = db.all_rows('SELECT * FROM text_items WHERE set_id=? ORDER BY position', (set_id,))
    if len(current) >= limits['max_messages_per_text']:
        raise HTTPException(400, f'Bu tarifda bitta reklamada {limits["max_messages_per_text"]} ta xabar mumkin.')
    if 'text' not in (limits['allowed_types'] or []):
        raise HTTPException(403, 'Matnli xabar ushbu tarifda mavjud emas.')
    if data.parse_mode == 'html' and not limits['premium']:
        raise HTTPException(403, 'Telegram formatlash Premium tarifida mavjud.')
    body = data.text.strip()
    if not body:
        raise HTTPException(400, 'Xabar matnini kiriting.')
    label = (data.button_label or '').strip() or None
    url = _validate_button_url(data.button_url)
    if bool(label) != bool(url):
        raise HTTPException(400, 'Knopka nomi va havolasi ikkalasi ham kiritilishi kerak.')
    if data.content_type == 'button' and not label:
        raise HTTPException(400, 'Knopkali xabar uchun tugma nomi va havolasi kerak.')
    if len(current):
        await _stop_text_set_plans(set_id, 'Reklama xabarlari o‘zgartirilmoqda')
    pos = max([int(x['position']) for x in current] + [0]) + 1
    item_id = db.execute("""INSERT INTO text_items(set_id,position,content_type,text,button_label,button_url,parse_mode,created_at)
                            VALUES(?,?,?,?,?,?,?,?)""",
                         (set_id, pos, 'text', body, label, url, data.parse_mode, int(time.time())))
    db.execute("UPDATE text_sets SET state='ready',updated_at=? WHERE id=?", (int(time.time()), set_id))
    return {'ok': True, 'item_id': item_id, 'position': pos, 'message_count': pos}

@app.post('/api/text-sets/{set_id}/media')
async def text_item_upload(set_id: int, file: UploadFile = File(...), caption: str = Form(''), content_type: str = Form(...), user=Depends(current_user)):
    uid = int(user['telegram_id'])
    ensure_owner('text_sets', set_id, uid)
    limits = plan_limits(user)
    if content_type not in {'photo','video'}:
        raise HTTPException(400, 'Faqat rasm yoki video yuklash mumkin.')
    if content_type not in (limits['allowed_types'] or []):
        raise HTTPException(403, f'{content_type.title()} yuklash Premium tarifida mavjud.')
    current = db.all_rows('SELECT * FROM text_items WHERE set_id=? ORDER BY position', (set_id,))
    if len(current) >= limits['max_messages_per_text']:
        raise HTTPException(400, f'Bu tarifda bitta reklamaga {limits["max_messages_per_text"]} ta xabar qo‘shish mumkin.')
    mime = (file.content_type or '').lower()
    allowed = mime.startswith('image/') if content_type == 'photo' else mime.startswith('video/')
    if not allowed:
        raise HTTPException(400, 'Fayl turi tanlangan media turiga mos emas.')
    max_bytes = int(os.getenv('MAX_MEDIA_BYTES','20971520'))
    suffix = Path(file.filename or '').suffix.lower()[:12]
    allowed_ext = {'.jpg','.jpeg','.png','.webp'} if content_type == 'photo' else {'.mp4','.mov','.m4v','.webm'}
    if suffix not in allowed_ext:
        suffix = '.jpg' if content_type == 'photo' else '.mp4'
    target = MEDIA_DIR / f'composer_{uid}_{uuid.uuid4().hex}{suffix}'
    size = 0
    try:
        with target.open('wb') as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk: break
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, f'Media fayl {max_bytes // (1024*1024)} MB dan katta bo‘lmasligi kerak.')
                out.write(chunk)
        if size == 0:
            raise HTTPException(400, 'Yuklangan fayl bo‘sh.')
        if current:
            await _stop_text_set_plans(set_id, 'Reklama xabarlari o‘zgartirilmoqda')
        pos = max([int(x['position']) for x in current] + [0]) + 1
        item_id = db.execute("""INSERT INTO text_items(set_id,position,content_type,text,file_path,file_name,created_at)
                                VALUES(?,?,?,?,?,?,?)""",
                             (set_id, pos, content_type, caption.strip() or None, str(target), file.filename or target.name, int(time.time())))
        db.execute("UPDATE text_sets SET state='ready',updated_at=? WHERE id=?", (int(time.time()), set_id))
        return {'ok':True,'item_id':item_id,'position':pos,'message_count':pos,'file_name':file.filename}
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

@app.patch('/api/text-sets/{set_id}/items/{item_id}')
async def text_item_patch(set_id: int, item_id: int, data: TextItemPatch, user=Depends(current_user)):
    ensure_owner('text_sets', set_id, int(user['telegram_id']))
    item = db.one('SELECT * FROM text_items WHERE id=? AND set_id=?', (item_id,set_id))
    if not item: raise HTTPException(404, 'Xabar topilmadi.')
    fields = data.model_dump(exclude_unset=True)
    if not fields: return {'ok':True,'changed':False}
    if 'text' in fields:
        fields['text'] = (fields['text'] or '').strip()
        if not fields['text']: raise HTTPException(400, 'Xabar matni bo‘sh bo‘lmasin.')
    if fields.get('parse_mode') == 'html' and not plan_limits(user)['premium']:
        raise HTTPException(403, 'Telegram formatlash Premium tarifida mavjud.')
    if 'button_url' in fields: fields['button_url'] = _validate_button_url(fields['button_url'])
    label = fields.get('button_label', item.get('button_label'))
    url = fields.get('button_url', item.get('button_url'))
    if bool((label or '').strip()) != bool(url): raise HTTPException(400, 'Knopka nomi va havolasi ikkalasi ham kiritilishi kerak.')
    await _stop_text_set_plans(set_id, 'Reklama xabari tahrirlanmoqda')
    assignments = ','.join(f'{key}=?' for key in fields)
    db.execute(f'UPDATE text_items SET {assignments} WHERE id=? AND set_id=?', (*fields.values(),item_id,set_id))
    return {'ok':True,'changed':True}

@app.delete('/api/text-sets/{set_id}/items/{item_id}')
async def text_item_delete(set_id: int, item_id: int, user=Depends(current_user)):
    ensure_owner('text_sets', set_id, int(user['telegram_id']))
    item = db.one('SELECT * FROM text_items WHERE id=? AND set_id=?', (item_id,set_id))
    if not item: raise HTTPException(404, 'Xabar topilmadi.')
    await _stop_text_set_plans(set_id, 'Reklama xabari o‘chirildi')
    db.execute('DELETE FROM text_items WHERE id=?', (item_id,))
    rows = db.all_rows('SELECT id,position FROM text_items WHERE set_id=? ORDER BY position,id', (set_id,))
    db.execute('UPDATE text_items SET position=position+10000 WHERE set_id=?', (set_id,))
    for pos, row in enumerate(rows, 1): db.execute('UPDATE text_items SET position=? WHERE id=?', (pos,row['id']))
    if item.get('file_path'):
        ref = db.one('SELECT id FROM text_items WHERE file_path=? LIMIT 1', (item['file_path'],))
        template_ref = db.one('SELECT id FROM ad_template_items WHERE file_path=? LIMIT 1', (item['file_path'],))
        if not ref and not template_ref: Path(item['file_path']).unlink(missing_ok=True)
    count = db.one('SELECT COUNT(*) AS n FROM text_items WHERE set_id=?',(set_id,))['n']
    db.execute("UPDATE text_sets SET state=?,updated_at=? WHERE id=?", ('ready' if count else 'empty',int(time.time()),set_id))
    return {'ok':True,'remaining':count}

@app.get('/api/ai/status')
async def ai_status(user=Depends(current_user)):
    return {'configured':bool(AI_API_KEY),'model':AI_MODEL if AI_API_KEY else None,'provider_base':AI_BASE_URL if AI_API_KEY else None}

@app.post('/api/ai/rewrite')
async def ai_rewrite(data: AIRewriteRequest, user=Depends(current_user)):
    if not AI_API_KEY:
        raise HTTPException(503, 'AI xizmati sozlanmagan. .env faylida AI_API_KEY, AI_BASE_URL va AI_MODEL kiriting.')
    import aiohttp
    tones = {'professional':'professional va ishonchli','friendly':'samimiy va do‘stona','sales':'sotuvga yo‘naltirilgan, ammo bosimsiz','concise':'qisqa va lo‘nda'}
    prompt = ('Quyidagi reklama matnini o‘zbek tilida 3 xil uslubda qayta yoz. Asl matndagi faktlar, narxlar, telefonlar, '
        'username va havolalarni aynan saqla. Yangi fakt, kafolat, chegirma yoki natijani to‘qib qo‘shma. '
        'Matnni aniq va tabiiy qil. Javob faqat JSON: {"variants":["...","...","..."]}. '
        f'Uslub: {tones[data.tone]}.\n\nASL MATN:\n{data.text}')
    timeout = aiohttp.ClientTimeout(total=40, connect=10)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(AI_BASE_URL + '/chat/completions',
                headers={'Authorization':'Bearer '+AI_API_KEY,'Content-Type':'application/json'},
                json={'model':AI_MODEL,'temperature':0.7,'messages':[{'role':'system','content':'You are a careful Uzbek advertising copy editor. Never invent facts.'},{'role':'user','content':prompt}]}) as resp:
                raw = await resp.text()
                if resp.status >= 400:
                    log.warning('AI provider returned HTTP %s: %s',resp.status,raw[:500])
                    raise HTTPException(502, f'AI provayderi xato qaytardi (HTTP {resp.status}). API kalit, model va balansni tekshiring.')
                payload = json.loads(raw)
        content = payload['choices'][0]['message']['content']
        if isinstance(content,list): content = ''.join(str(x.get('text','')) for x in content if isinstance(x,dict))
        text = str(content).strip()
        text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text, flags=re.I)
        parsed = json.loads(text)
        variants = [str(x).strip() for x in parsed.get('variants',[]) if str(x).strip()]
        if len(variants) != 3 or any(len(x)>4000 for x in variants):
            raise ValueError('AI uchta yaroqli variant qaytarmadi.')
        return {'variants':variants,'model':AI_MODEL}
    except HTTPException: raise
    except (asyncio.TimeoutError, OSError) as exc:
        raise HTTPException(504, 'AI javobi vaqtida kelmadi. Matningiz saqlangan, qayta urinib ko‘ring.') from exc
    except Exception as exc:
        log.exception('AI rewrite failed')
        raise HTTPException(502, 'AI javobini o‘qib bo‘lmadi. Boshqa model yoki provider sozlamasini tekshiring.') from exc

@app.post('/api/text-sets/{set_id}/view')
async def text_set_view(set_id: int, user=Depends(current_user)):
    row = ensure_owner('text_sets',set_id,int(user['telegram_id']))
    items = db.get_text_items(set_id)
    await bot.send_message(int(user['telegram_id']), f'«{row["name"]}» — ID {set_id}, {len(items)} ta xabar:')
    for x in items:
        ctype = x['content_type']; body=x.get('text') or ''
        if ctype in ('text', 'button'):
            preview_markup = None
            if x.get('button_label') and x.get('button_url'):
                preview_markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=x['button_label'][:64], url=x['button_url'])]])
            await bot.send_message(int(user['telegram_id']), body or ' ', parse_mode='HTML' if x.get('parse_mode') == 'html' else None, reply_markup=preview_markup)
        elif ctype == 'forward':
            await bot.send_message(int(user['telegram_id']), 'Bu xabar asl kanal/guruh postidan Forward qilinadi. Oldindan ko‘rish nusxa yubormaydi.')
        elif x.get('file_path') and Path(x['file_path']).is_file():
            media=FSInputFile(x['file_path'])
            senders={'photo':bot.send_photo,'video':bot.send_video,'audio':bot.send_audio,'voice':bot.send_voice,'animation':bot.send_animation,'document':bot.send_document}
            if ctype == 'video_note': await bot.send_video_note(int(user['telegram_id']),media)
            else:
                sender=senders.get(ctype,bot.send_document)
                await sender(int(user['telegram_id']),media,caption=body or None)
        else: await bot.send_message(int(user['telegram_id']),f'[Fayl topilmadi: {x.get("file_name")}]')
    return {'ok':True}

def _cleanup_media_if_unreferenced(paths):
    """Delete local media only after both message and template snapshots stop referencing it."""
    roots = (MEDIA_DIR.resolve(), TEMPLATE_MEDIA_DIR.resolve())
    seen = set()
    for raw in paths:
        if not raw:
            continue
        path = Path(str(raw))
        try:
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            if not any(resolved == root or root in resolved.parents for root in roots):
                log.warning('Refusing to remove media outside managed folders: %s', resolved)
                continue
            referenced = db.one(
                'SELECT 1 AS yes FROM text_items WHERE file_path=? '
                'UNION SELECT 1 AS yes FROM ad_template_items WHERE file_path=? LIMIT 1',
                (str(path), str(path)),
            )
            if not referenced:
                resolved.unlink(missing_ok=True)
        except Exception:
            log.exception('Media reference cleanup failed for %s', raw)


@app.delete('/api/text-sets/{set_id}')
async def text_set_delete(set_id: int, user=Depends(current_user)):
    ensure_owner('text_sets',set_id,int(user['telegram_id']))
    linked=db.all_rows('SELECT id FROM processes WHERE text_set_id=?',(set_id,))
    if linked: raise HTTPException(409,'Bu xabarlar to‘plami rejalarda ishlatilmoqda. Avval rejalarga boshqa xabarlar to‘plamini tanlang yoki rejalarni o‘chiring.')
    paths = [item.get('file_path') for item in db.get_text_items(set_id) if item.get('file_path')]
    db.execute('DELETE FROM text_sets WHERE id=?', (set_id,))
    _cleanup_media_if_unreferenced(paths)
    return {'ok':True}

@app.post('/api/text-sets/bulk-delete')
async def text_sets_bulk_delete(data: dict, user=Depends(current_user)):
    ids=data.get('ids',[])
    if not isinstance(ids,list) or len(ids)>100: raise HTTPException(400,'ID ro‘yxati noto‘g‘ri.')
    clean_ids=[]
    for sid in ids:
        ensure_owner('text_sets',int(sid),int(user['telegram_id']))
        if db.one('SELECT id FROM processes WHERE text_set_id=? LIMIT 1',(int(sid),)): raise HTTPException(409,f'Xabarlar to‘plami #{sid} rejalarda ishlatilmoqda.')
        clean_ids.append(int(sid))
    paths = []
    for sid in clean_ids:
        paths.extend(item.get('file_path') for item in db.get_text_items(sid) if item.get('file_path'))
        db.execute('DELETE FROM text_sets WHERE id=?',(sid,))
    _cleanup_media_if_unreferenced(paths)
    return {'ok':True,'deleted':len(ids)}

@app.post('/api/text-sets/{set_id}/pin')
async def text_set_pin(set_id: int, user=Depends(current_user)):
    row = ensure_owner('text_sets',set_id,int(user['telegram_id']))
    db.execute('UPDATE text_sets SET pinned=? WHERE id=?', (0 if row['pinned'] else 1,set_id))
    return {'ok':True,'pinned':not bool(row['pinned'])}


def _template_items(template_id: int):
    return db.all_rows('SELECT * FROM ad_template_items WHERE template_id=? ORDER BY position,id', (template_id,))

def _template_groups(template_id: int):
    return db.all_rows('SELECT * FROM ad_template_groups WHERE template_id=? ORDER BY position,id', (template_id,))

@app.get('/api/ad-templates')
async def ad_templates(user=Depends(current_user)):
    uid = int(user['telegram_id'])
    rows = db.all_rows('''SELECT t.*,
        (SELECT COUNT(*) FROM ad_template_items i WHERE i.template_id=t.id) AS message_count,
        (SELECT COUNT(*) FROM ad_template_groups g WHERE g.template_id=t.id) AS group_count
        FROM ad_templates t WHERE t.telegram_id=? ORDER BY t.updated_at DESC,t.id DESC''', (uid,))
    lim = plan_limits(user)['max_ad_templates']
    return {'items':rows,'limit':lim,'used':len(rows),'premium':plan_limits(user)['premium']}

@app.post('/api/ad-templates')
async def ad_template_create(data: AdTemplateCreate, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    if not data.name.strip():
        raise HTTPException(400, 'Shablon nomini kiriting.')
    limits = plan_limits(user)
    count = db.one('SELECT COUNT(*) AS n FROM ad_templates WHERE telegram_id=?',(uid,))['n']
    if count >= limits['max_ad_templates']:
        raise HTTPException(400, f'Sizning tarifingizda {limits["max_ad_templates"]} ta tayyor reklama shabloni saqlash mumkin.')
    process = ensure_owner('processes', data.process_id, uid)
    items = db.get_text_items(int(process['text_set_id']))
    groups = db.all_rows('SELECT * FROM group_set_items WHERE set_id=? ORDER BY id',(int(process['group_set_id']),))
    if not items: raise HTTPException(400, 'Shablon saqlash uchun avval reklama xabarini qo‘shing.')
    copied_files = []
    template_id = None
    try:
        now = int(time.time())
        template_id = db.execute('''INSERT INTO ad_templates(telegram_id,name,cycle_minutes,group_delay_seconds,reply_enabled,final_ad_enabled,auto_remove,created_at,updated_at)
                                    VALUES(?,?,?,?,?,?,?,?,?)''',
            (uid,data.name.strip(),int(process['cycle_minutes']),int(process['group_delay_seconds']),int(process['reply_enabled']),int(process['final_ad_enabled']),int(process['auto_remove']),now,now))
        item_rows = []
        for item in items:
            path = item.get('file_path')
            if path:
                source = Path(path)
                if not source.is_file(): raise HTTPException(409, f'Shablondagi media fayl topilmadi: {item.get("file_name") or source.name}')
                dest = TEMPLATE_MEDIA_DIR / f'tpl_{uid}_{uuid.uuid4().hex}{source.suffix.lower()}'
                shutil.copy2(source,dest); copied_files.append(str(dest)); path = str(dest)
            item_rows.append((template_id,int(item['position']),item['content_type'],item.get('text'),path,item.get('file_name'),item.get('button_label'),item.get('button_url'),item.get('parse_mode') or 'plain',item.get('forward_chat_id'),item.get('forward_message_id'),now))
        db.executemany('''INSERT INTO ad_template_items(template_id,position,content_type,text,file_path,file_name,button_label,button_url,parse_mode,forward_chat_id,forward_message_id,created_at)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',item_rows)
        db.executemany('''INSERT INTO ad_template_groups(template_id,group_id,group_title,group_kind,group_username,group_link,position)
                          VALUES(?,?,?,?,?,?,?)''',[(template_id,int(g['group_id']),g['group_title'],g['group_kind'],g.get('group_username'),g.get('group_link'),i) for i,g in enumerate(groups,1)])
        return {'ok':True,'id':template_id,'message_count':len(items),'group_count':len(groups)}
    except Exception:
        if template_id:
            db.execute('DELETE FROM ad_templates WHERE id=?',(template_id,))
        for path in copied_files: Path(path).unlink(missing_ok=True)
        raise

@app.patch('/api/ad-templates/{template_id}')
async def ad_template_rename(template_id: int, data: AdTemplateRename, user=Depends(current_user)):
    ensure_owner('ad_templates',template_id,int(user['telegram_id']))
    name=data.name.strip()
    if not name: raise HTTPException(400,'Shablon nomini kiriting.')
    db.execute('UPDATE ad_templates SET name=?,updated_at=? WHERE id=?',(name,int(time.time()),template_id))
    return {'ok':True,'name':name}

@app.post('/api/ad-templates/{template_id}/apply')
async def ad_template_apply(template_id: int, user=Depends(current_user)):
    uid=int(user['telegram_id']); require_connected_account(user)
    template=ensure_owner('ad_templates',template_id,uid)
    items=_template_items(template_id); groups=_template_groups(template_id)
    if not items: raise HTTPException(409,'Shablonda xabar topilmadi. Avval reklama xabarini qo‘shing.')
    text_set_id=template.get('materialized_text_set_id'); group_set_id=template.get('materialized_group_set_id'); process_id=template.get('materialized_process_id')
    process = db.one('SELECT * FROM processes WHERE id=? AND telegram_id=?',(process_id,uid)) if process_id else None
    if process and process['state']=='running':
        await process_manager.stop(int(process_id),'Boshqa reklama shabloni tanlandi')
        process = db.one('SELECT * FROM processes WHERE id=? AND telegram_id=?',(process_id,uid))
    # Materialized collections may only be reset when no other plan depends on them.
    if process:
        shared_text=db.one('SELECT COUNT(*) AS n FROM processes WHERE text_set_id=? AND id<>?',(process['text_set_id'],process['id']))['n']
        shared_groups=db.one('SELECT COUNT(*) AS n FROM processes WHERE group_set_id=? AND id<>?',(process['group_set_id'],process['id']))['n']
        if shared_text or shared_groups:
            raise HTTPException(409,'Bu shablonning oldingi materiallari boshqa reja bilan ulashilgan. Avval u rejalardan boshqa to‘plam tanlang.')
        text_set_id=int(process['text_set_id']); group_set_id=int(process['group_set_id'])
    else:
        limits = plan_limits(user)
        # Keep previously materialized sets when they still exist and are not
        # attached to another plan. This makes repeated "Hozir shu" idempotent
        # and avoids consuming collection quotas after a plan is deleted.
        reusable_text = None
        reusable_groups = None
        if text_set_id:
            candidate = db.one('SELECT * FROM text_sets WHERE id=? AND telegram_id=?', (int(text_set_id), uid))
            if candidate and candidate.get('state') != 'collecting':
                linked = db.one('SELECT COUNT(*) AS n FROM processes WHERE text_set_id=?', (int(text_set_id),))['n']
                if not linked:
                    reusable_text = int(text_set_id)
        if group_set_id:
            candidate = db.one('SELECT id FROM group_sets WHERE id=? AND telegram_id=?', (int(group_set_id), uid))
            if candidate:
                linked = db.one('SELECT COUNT(*) AS n FROM processes WHERE group_set_id=?', (int(group_set_id),))['n']
                if not linked:
                    reusable_groups = int(group_set_id)
        create_text = reusable_text is None
        create_groups = reusable_groups is None
        text_count = db.one('SELECT COUNT(*) AS n FROM text_sets WHERE telegram_id=?', (uid,))['n']
        group_count = db.one('SELECT COUNT(*) AS n FROM group_sets WHERE telegram_id=?', (uid,))['n']
        if create_text and text_count >= limits['max_text_sets']:
            raise HTTPException(400, 'Shablonni qo‘llash uchun Xabarlar to‘plami limiti bo‘sh bo‘lishi kerak. Keraksiz to‘plamni o‘chiring yoki tarifni yangilang.')
        if create_groups and group_count >= limits['max_group_sets']:
            raise HTTPException(400, 'Shablonni qo‘llash uchun Guruhlar to‘plami limiti bo‘sh bo‘lishi kerak. Keraksiz to‘plamni o‘chiring yoki tarifni yangilang.')
        now = int(time.time())
        if reusable_text:
            text_set_id = reusable_text
        else:
            # Applying a saved ad must not pause an unrelated message collection.
            text_set_id = db.execute(
                "INSERT INTO text_sets(telegram_id,name,state,collect_mode,created_at,updated_at) VALUES(?,?,'ready','text',?,?)",
                (uid, (template['name'][:68] + ' — xabar')[:80], now, now),
            )
        group_set_id = reusable_groups or db.execute(
            'INSERT INTO group_sets(telegram_id,name,auto_remove,created_at,updated_at) VALUES(?,?,?,?,?)',
            (uid, (template['name'][:68] + ' — guruh')[:80], int(template['auto_remove']), now, now),
        )
    now=int(time.time())
    # Ensure template material is applied as a complete snapshot, never as a pointer to current editable content.
    db.execute('DELETE FROM text_items WHERE set_id=?',(text_set_id,))
    db.executemany('''INSERT INTO text_items(set_id,position,content_type,text,file_path,file_name,button_label,button_url,parse_mode,forward_chat_id,forward_message_id,created_at)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',[(text_set_id,int(x['position']),x['content_type'],x.get('text'),x.get('file_path'),x.get('file_name'),x.get('button_label'),x.get('button_url'),x.get('parse_mode') or 'plain',x.get('forward_chat_id'),x.get('forward_message_id'),now) for x in items])
    db.execute("UPDATE text_sets SET state='ready',updated_at=? WHERE id=?",(now,text_set_id))
    db.execute('DELETE FROM group_set_items WHERE set_id=?',(group_set_id,))
    db.executemany('''INSERT INTO group_set_items(set_id,group_id,group_title,group_kind,group_username,group_link,created_at)
                      VALUES(?,?,?,?,?,?,?)''',[(group_set_id,int(g['group_id']),g['group_title'],g['group_kind'],g.get('group_username'),g.get('group_link'),now) for g in groups])
    db.execute('UPDATE group_sets SET auto_remove=?,updated_at=? WHERE id=?',(int(template['auto_remove']),now,group_set_id))
    if process:
        db.execute('''UPDATE processes SET name=?,group_set_id=?,text_set_id=?,cycle_minutes=?,group_delay_seconds=?,reply_enabled=?,final_ad_enabled=?,auto_remove=?,state='stopped',last_error=NULL,updated_at=? WHERE id=?''',
            (template['name'],group_set_id,text_set_id,int(template['cycle_minutes']),int(template['group_delay_seconds']),int(template['reply_enabled']),int(template['final_ad_enabled']),int(template['auto_remove']),now,process_id))
    else:
        process_id=db.execute('''INSERT INTO processes(telegram_id,name,group_set_id,text_set_id,cycle_minutes,group_delay_seconds,reply_enabled,final_ad_enabled,auto_remove,state,created_at,updated_at)
                                 VALUES(?,?,?,?,?,?,?,?,?,'stopped',?,?)''',
            (uid,template['name'],group_set_id,text_set_id,int(template['cycle_minutes']),int(template['group_delay_seconds']),int(template['reply_enabled']),int(template['final_ad_enabled']),int(template['auto_remove']),now,now))
    db.execute('UPDATE ad_templates SET materialized_text_set_id=?,materialized_group_set_id=?,materialized_process_id=?,last_applied_at=?,updated_at=? WHERE id=?',
               (text_set_id,group_set_id,process_id,now,now,template_id))
    return {'ok':True,'process_id':int(process_id),'text_set_id':text_set_id,'group_set_id':group_set_id,'state':'stopped','started':False}

@app.delete('/api/ad-templates/{template_id}')
async def ad_template_delete(template_id: int, user=Depends(current_user)):
    ensure_owner('ad_templates',template_id,int(user['telegram_id']))
    paths = [x['file_path'] for x in _template_items(template_id) if x.get('file_path')]
    db.execute('DELETE FROM ad_templates WHERE id=?',(template_id,))
    _cleanup_media_if_unreferenced(paths)
    return {'ok':True}

@app.get('/api/processes')
async def processes(user=Depends(current_user)):
    rows = db.all_rows('SELECT * FROM processes WHERE telegram_id=? ORDER BY id DESC', (user['telegram_id'],))
    return {'items':[serialize_process(x) for x in rows]}

@app.post('/api/processes')
async def process_create(data: ProcessCreate, user=Depends(current_user)):
    require_connected_account(user)
    try:
        if not data.name.strip(): raise ValueError('Reja nomi bo‘sh bo‘lmasin.')
        limits = plan_limits(user); premium=limits['premium']; uid=int(user['telegram_id'])
        running = db.one("SELECT COUNT(*) AS n FROM processes WHERE telegram_id=? AND state='running'", (uid,))['n']
        if running >= limits['max_processes']: raise ValueError(f'Bir vaqtda {limits["max_processes"]} ta reklama rejasi ishlashi mumkin.')
        gs = ensure_owner('group_sets',data.group_set_id,uid)
        ts = ensure_owner('text_sets',data.text_set_id,uid)
        if ts['state'] != 'ready' or not db.get_text_items(ts['id']): raise ValueError('Xabarlar to‘plamini avval botda “Tugatdim” bilan saqlang.')
        cycle = data.cycle_minutes if premium and data.cycle_minutes is not None else int(db.setting('free_cycle_minutes',30))
        delay = data.group_delay_seconds if premium and data.group_delay_seconds is not None else int(db.setting('free_group_delay_seconds',30))
        min_cycle=int(db.setting('min_cycle_minutes',1)); min_delay=int(db.setting('min_group_delay_seconds',1))
        max_cycle=int(db.setting('max_cycle_minutes',10080)); max_delay=int(db.setting('max_group_delay_seconds',86400))
        if not min_cycle <= cycle <= max_cycle: raise ValueError(f'Takrorlash oralig‘i {min_cycle}–{max_cycle} daqiqa bo‘lishi kerak.')
        if not min_delay <= delay <= max_delay: raise ValueError(f'Guruhlar oralig‘i {min_delay}–{max_delay} soniya bo‘lishi kerak.')
        reply = bool(data.reply_enabled and premium and db.setting('premium_reply_enabled',1))
        final_ad = bool(data.final_ad_enabled) if premium and db.setting('premium_final_ad_optional',1) else True
        auto_remove = int(gs.get('auto_remove',0)) if premium else 0
        now=int(time.time())
        pid=db.execute('''INSERT INTO processes(telegram_id,name,group_set_id,text_set_id,cycle_minutes,group_delay_seconds,reply_enabled,final_ad_enabled,auto_remove,state,created_at,updated_at)
                          VALUES(?,?,?,?,?,?,?,?,?,'stopped',?,?)''', (uid,data.name.strip(),gs['id'],ts['id'],cycle,delay,int(reply),int(final_ad),auto_remove,now,now))
        return {'ok':True,'id':pid,'cycle_minutes':cycle,'group_delay_seconds':delay,'reply_enabled':reply,'final_ad_enabled':final_ad}
    except Exception as e: raise http_error(e)

@app.get('/api/processes/{process_id}/stats')
async def process_stats(process_id: int, user=Depends(current_user)):
    ensure_owner('processes',process_id,int(user['telegram_id']))
    groups=db.all_rows('''SELECT d.group_id,
        COALESCE(MAX(d.group_title), MAX(g.group_title), CAST(d.group_id AS TEXT)) AS group_title,
        COALESCE(MAX(d.group_link), '') AS group_link,
        (SELECT d2.error FROM deliveries d2 WHERE d2.process_id=d.process_id AND d2.group_id=d.group_id
         AND d2.state IN ('failed','unknown') ORDER BY d2.updated_at DESC,d2.id DESC LIMIT 1) AS last_error,
        COUNT(*) AS total,
        SUM(CASE WHEN d.state='sent' THEN 1 ELSE 0 END) AS sent,
        SUM(CASE WHEN d.state='failed' THEN 1 ELSE 0 END) AS failed,
        SUM(CASE WHEN d.state='unknown' THEN 1 ELSE 0 END) AS unknown
        FROM deliveries d
        JOIN processes p ON p.id=d.process_id
        LEFT JOIN group_set_items g ON g.set_id=p.group_set_id AND g.group_id=d.group_id
        WHERE d.process_id=? GROUP BY d.group_id ORDER BY d.group_id''',(process_id,))
    cycles=db.all_rows('''SELECT cycle_no,COUNT(*) AS total,
        SUM(CASE WHEN state='sent' THEN 1 ELSE 0 END) AS sent
        FROM deliveries WHERE process_id=? GROUP BY cycle_no ORDER BY cycle_no DESC LIMIT 100''',(process_id,))
    return {'groups':groups,'cycles':cycles}

@app.post('/api/processes/{process_id}/start')
async def process_start(process_id: int, data: ProcessStart, user=Depends(current_user)):
    require_connected_account(user)
    ensure_owner('processes',process_id,int(user['telegram_id']))
    if not data.risk_confirmed:
        raise HTTPException(400,'Rejani boshlashdan oldin reklama joylashtirish ruxsati va Telegram cheklovlari xavfini tushunganingizni tasdiqlang.')
    try:
        limits=plan_limits(user)
        running=db.one("SELECT COUNT(*) AS n FROM processes WHERE telegram_id=? AND state='running'", (user['telegram_id'],))['n']
        if running >= limits['max_processes']: raise ValueError(f'Faol reklama rejalari limiti {limits["max_processes"]} ta.')
        await process_manager.start(process_id)
        return {'ok':True}
    except Exception as e: raise http_error(e)

@app.post('/api/processes/{process_id}/stop')
async def process_stop(process_id: int, user=Depends(current_user)):
    ensure_owner('processes',process_id,int(user['telegram_id']))
    await process_manager.stop(process_id)
    return {'ok':True}

@app.patch('/api/processes/{process_id}')
async def process_patch(process_id: int, data: ProcessPatch, user=Depends(current_user)):
    row = ensure_owner('processes', process_id, int(user['telegram_id']))
    fields = {k: v for k, v in data.model_dump(exclude_none=True).items()}
    if any(k in fields for k in ('group_set_id','text_set_id','cycle_minutes','group_delay_seconds','reply_enabled','final_ad_enabled')):
        require_connected_account(user)
    limits = plan_limits(user)
    premium = limits['premium']

    if not premium:
        fields.pop('cycle_minutes', None)
        fields.pop('group_delay_seconds', None)
        fields['reply_enabled'] = False
        fields['final_ad_enabled'] = True
    else:
        if 'reply_enabled' in fields and not db.setting('premium_reply_enabled', 1):
            fields['reply_enabled'] = False
        if 'final_ad_enabled' in fields and not db.setting('premium_final_ad_optional', 1):
            fields['final_ad_enabled'] = True

    if 'name' in fields:
        fields['name'] = fields['name'].strip()
        if not fields['name']:
            raise HTTPException(400, 'Reja nomi bo‘sh bo‘lmasin.')

    if 'group_set_id' in fields:
        group_set = ensure_owner('group_sets', fields['group_set_id'], int(user['telegram_id']))
        if not db.all_rows('SELECT id FROM group_set_items WHERE set_id=?', (group_set['id'],)):
            raise HTTPException(400, 'Tanlangan guruhlar to‘plamida guruh yo‘q.')
        fields['auto_remove'] = int(bool(group_set['auto_remove']) and premium)

    if 'text_set_id' in fields:
        text_set = ensure_owner('text_sets', fields['text_set_id'], int(user['telegram_id']))
        if text_set['state'] != 'ready' or not db.get_text_items(text_set['id']):
            raise HTTPException(400, 'Tanlangan xabarlar to‘plami tayyor emas.')

    min_cycle = int(db.setting('min_cycle_minutes', 1))
    min_delay = int(db.setting('min_group_delay_seconds', 1))
    max_cycle = int(db.setting('max_cycle_minutes', 10080))
    max_delay = int(db.setting('max_group_delay_seconds', 86400))
    if 'cycle_minutes' in fields and not min_cycle <= fields['cycle_minutes'] <= max_cycle:
        raise HTTPException(400, 'Rejani takrorlash oralig‘i ruxsat etilgan chegaradan tashqarida.')
    if 'group_delay_seconds' in fields and not min_delay <= fields['group_delay_seconds'] <= max_delay:
        raise HTTPException(400, 'Guruhlar orasidagi tanaffus ruxsat etilgan chegaradan tashqarida.')

    fields = {key: value for key, value in fields.items() if value != row.get(key)}
    requires_stop = any(key != 'name' for key in fields)
    if fields:
        # A rejected edit must not stop a running plan. Stop only after validation.
        if requires_stop:
            await process_manager.stop(process_id, 'Tahrirlash uchun to‘xtatildi')
        sql = ', '.join(f'{key}=?' for key in fields)
        db.execute(f'UPDATE processes SET {sql},updated_at=? WHERE id=?',
                   (*fields.values(), int(time.time()), process_id))
    return {'ok': True, 'state': 'stopped' if requires_stop else row['state']}

@app.delete('/api/processes/{process_id}')
async def process_delete(process_id: int, user=Depends(current_user)):
    ensure_owner('processes',process_id,int(user['telegram_id']))
    await process_manager.stop(process_id,'Reja o‘chirildi')
    db.execute('UPDATE ad_templates SET materialized_process_id=NULL,updated_at=? WHERE materialized_process_id=?', (int(time.time()), process_id))
    db.execute('DELETE FROM processes WHERE id=?', (process_id,))
    return {'ok':True}

@app.get('/api/stats')
async def stats(user=Depends(current_user)):
    uid=int(user['telegram_id'])
    # Both deliveries and processes have a `state` column; qualify it to
    # avoid SQLite's "ambiguous column name: state" on the joined query.
    counts=db.one('''SELECT COUNT(d.id) AS total,
                     SUM(CASE WHEN d.state='sent' THEN 1 ELSE 0 END) AS sent,
                     SUM(CASE WHEN d.state='failed' THEN 1 ELSE 0 END) AS failed,
                     SUM(CASE WHEN d.state='unknown' THEN 1 ELSE 0 END) AS unknown
                     FROM deliveries AS d
                     JOIN processes AS p ON p.id=d.process_id
                     WHERE p.telegram_id=?''',(uid,)) or {}
    replies=db.one('SELECT COUNT(*) AS n FROM replies WHERE telegram_id=?',(uid,))['n']
    groups=db.one('SELECT COUNT(*) AS n FROM group_set_items g JOIN group_sets s ON s.id=g.set_id WHERE s.telegram_id=?',(uid,))['n']
    text_sets=db.one('SELECT COUNT(*) AS n FROM text_sets WHERE telegram_id=?',(uid,))['n']
    processes=db.one('SELECT COUNT(*) AS n FROM processes WHERE telegram_id=?',(uid,))['n']
    return {'sent':int(counts.get('sent') or 0),'failed':int(counts.get('failed') or 0),'unknown':int(counts.get('unknown') or 0),'attempts':int(counts.get('total') or 0),'replies':int(replies),'groups_saved':int(groups),'text_sets':int(text_sets),'processes':int(processes)}

@app.delete('/api/account')
async def disconnect_account(user=Depends(current_user)):
    uid=int(user['telegram_id'])
    await process_manager.stop_user(uid,'Telegram akkaunt uzildi')
    try:
        await auto_clock_service.service.disable(uid)
    except Exception:
        log.exception('Auto Clock restore before account disconnect failed for user %s', uid)
    revoked=await client_pool.logout(uid)
    db.execute('DELETE FROM accounts WHERE telegram_id=?',(uid,))
    return {'ok':True,'telegram_session_revoked':revoked}


@app.get('/api/missions')
async def missions_list(user=Depends(current_user)):
    uid = int(user['telegram_id'])
    if not db.user_is_premium(user):
        raise HTTPException(403, '«Pul ishlash» bo‘limi faqat Premium foydalanuvchilar uchun.')
    from . import missions as mission_service
    items = mission_service.list_available_missions(uid)
    summary = mission_service.get_mission_summary(uid)
    return {'ok': True, 'items': items, 'badge_count': len(items), **summary,
            'currency_name': str(db.setting('currency_name', 'kredit'))}

@app.put('/api/missions/auto')
async def missions_auto_toggle(data: AutoMissionPatch, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    if not db.user_is_premium(user):
        raise HTTPException(403, 'Auto-missiya faqat Premium foydalanuvchilar uchun.')
    if data.auto_mission and not db.one('SELECT 1 FROM accounts WHERE telegram_id=?', (uid,)):
        raise HTTPException(400, 'Auto-missiyani yoqish uchun avval Telegram akkauntingizni ulang.')
    db.execute('UPDATE users SET auto_mission=?,updated_at=? WHERE telegram_id=?',
               (1 if data.auto_mission else 0, int(time.time()), uid))
    from . import missions as mission_service
    return {'ok': True, **mission_service.get_mission_summary(uid)}

@app.post('/api/missions/{mission_id}/complete')
async def missions_complete(mission_id: int, user=Depends(current_user)):
    uid = int(user['telegram_id'])
    if not db.user_is_premium(user):
        raise HTTPException(403, 'Missiyalar faqat Premium foydalanuvchilar uchun.')
    from . import missions as mission_service
    m = db.one(
        'SELECT m.*, c.chat_id FROM missions m JOIN subscriber_campaigns c ON c.id=m.campaign_id WHERE m.id=?',
        (mission_id,),
    )
    if not m:
        raise HTTPException(404, 'Missiya topilmadi.')
    try:
        member = await bot.get_chat_member(int(m['chat_id']), uid)
    except Exception as exc:
        raise HTTPException(400, f'Guruh a’zoligini tekshirib bo‘lmadi: {type(exc).__name__}')
    if not campaign_service.member_is_present(member):
        raise HTTPException(400, 'Hali guruhga obuna bo‘lmagansiz. Avval guruhga kiring, so‘ng tekshiring.')
    try:
        return mission_service.claim_mission(uid, mission_id, via_auto=False)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

@app.get('/api/premium')
async def premium_info(user=Depends(current_user)):
    limits = plan_limits(user)
    dm_plan = dm_service.plan_info(int(user['telegram_id']))
    premium_features = [
        {'title':'Kengaytirilgan guruhlar','description':'Ko‘proq guruhlar to‘plami va har birida ko‘proq guruh.'},
        {'title':'Kengaytirilgan xabarlar','description':'Har bir xabarlar to‘plamida ko‘proq matn va media.'},
        {'title':'Parallel rejalar','description':'Bir vaqtda bir nechta reklama jarayonini boshqarish.'},
        {'title':'Barcha media formatlari','description':'Rasm, video, audio, hujjat, voice va boshqa formatlar.'},
        {'title':'Guruh reply kuzatuvi','description':'O‘z akkauntingiz yuborgan xabarlarga kelgan javoblarni kuzatish va boshqarish.'},
        {'title':'Kengaytirilgan DM kvotasi','description':'Kuniga 300 tagacha shaxsiy javob; har bir chat limiti alohida ∞ qilinishi mumkin.'},
        {'title':'Ko‘proq kalit-so‘z qoidalari','description':'DM uchun 25 tagacha maxsus javob qoidasi va standart fallback zanjiri.'},
        {'title':'Ish jadvali va salomlashuv','description':'Hafta kunlari, vaqt mintaqasi, tungi smena, ish/ishdan tashqari va salomlashuv javoblari.'},
        {'title':'Suhbat boshqaruvi','description':'Pauza, operatorga topshirish, istisno va javoblar tarixini boshqarish.'},
        {'title':'Kampaniya obunasidan ozodlik','description':'Premium foydalanuvchiga majburiy guruh a’zoligi talab qilinmaydi.'},
        {'title':'Kengaytirilgan reklama boshqaruvi','description':'Bir vaqtda ko‘proq reja, media formatlari va qo‘shimcha reklama sozlamalari.'},
    ]
    comparison = [
        {'title':'Guruhlar to‘plami','free':int(db.setting('free_max_group_sets',3)),'premium':int(db.setting('premium_max_group_sets',10))},
        {'title':'Bir to‘plamdagi guruhlar','free':int(db.setting('free_max_groups_per_set',5)),'premium':int(db.setting('premium_max_groups_per_set',20))},
        {'title':'Xabarlar to‘plami','free':int(db.setting('free_max_text_sets',3)),'premium':int(db.setting('premium_max_text_sets',15))},
        {'title':'Bir to‘plamdagi xabarlar','free':int(db.setting('free_max_messages_per_text',1)),'premium':int(db.setting('premium_max_messages_per_text',5))},
        {'title':'Tayyor reklama shablonlari','free':int(db.setting('free_max_ad_templates',1)),'premium':int(db.setting('premium_max_ad_templates',3))},
        {'title':'Parallel reklama rejalari','free':int(db.setting('free_max_processes',1)),'premium':int(db.setting('premium_max_processes',3))},
        {'title':'DM kunlik umumiy kvota','free':int(db.setting('dm_free_daily_total',20)),'premium':int(db.setting('dm_premium_daily_total',300))},
        {'title':'DM maxsus qoidalari','free':3,'premium':25},
        {'title':'DM guruh reply','free':'Yopiq','premium':'Faol'},
        {'title':'Obunachi kampaniyasi obuna talabi','free':'Ko‘pi bilan 3 ta','premium':'Talab qilinmaydi'},
        {'title':'DM bir suhbat limiti','free':'Tarifga muvofiq','premium':'∞ sozlash mumkin'},
    ]
    return {'price_stars':int(db.setting('premium_price_stars',100)),'price_credits':int(db.setting('premium_price_credits',100)),
            'days':int(db.setting('premium_days',30)), 'premium':db.user_is_premium(user),
            'premium_until':user['premium_until'],'balance':user['balance'], 'limits':limits,
            'dm_plan':dm_plan, 'features':premium_features, 'comparison':comparison,
            'campaign_exemption':True,
            'currency_name':str(db.setting('currency_name','kredit'))}

@app.get('/api/payments')
async def payment_history(user=Depends(current_user)):
    rows=db.all_rows('SELECT id,currency,amount,days,status,created_at,paid_at FROM payments WHERE telegram_id=? ORDER BY id DESC LIMIT 50',(user['telegram_id'],))
    return {'items':rows}

@app.get('/api/transactions')
async def transactions(user=Depends(current_user)):
    return {'items':db.all_rows('SELECT kind,amount,balance_after,note,created_at FROM transactions WHERE telegram_id=? ORDER BY id DESC LIMIT 100',(user['telegram_id'],))}

@app.post('/api/premium/buy-with-balance')
async def premium_buy_with_balance(user=Depends(current_user)):
    price=int(db.setting('premium_price_credits',100)); days=int(db.setting('premium_days',30)); uid=int(user['telegram_id'])
    if price<=0 or days<=0: raise HTTPException(400,'Premium tarif sozlanmagan.')
    min_req = int(user.get('min_premium_days_required') or 0)
    if min_req > 0 and days < min_req:
        raise HTTPException(400, f'Missiya qoidalarini buzganingiz sababli kamida {min_req} kunlik (3 oylik) Premium olishingiz kerak.')
    with db._lock:
        c=db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            cur=c.execute('UPDATE users SET balance=balance-?,updated_at=? WHERE telegram_id=? AND balance>=?',(price,int(time.time()),uid,price))
            if cur.rowcount!=1:
                c.rollback(); raise HTTPException(400,f'Balans yetarli emas. Kerak: {price} {db.setting("currency_name", "kredit")}.')
            u=c.execute('SELECT premium_until FROM users WHERE telegram_id=?',(uid,)).fetchone()
            base=max(int(time.time()),int(u['premium_until'] or 0))
            until=base+days*86400
            c.execute("UPDATE users SET premium_until=?,plan='premium',updated_at=? WHERE telegram_id=?",(until,int(time.time()),uid))
            bal=c.execute('SELECT balance FROM users WHERE telegram_id=?',(uid,)).fetchone()['balance']
            c.execute('INSERT INTO transactions(telegram_id,kind,amount,balance_after,note,created_at) VALUES(?,?,?,?,?,?)',(uid,'premium_purchase',-price,bal,f'{days} kunlik Premium',int(time.time())))
            c.commit()
        finally: c.close()
    return {'ok':True,'premium_until':until,'spent':price}

@app.post('/api/premium/buy')
async def premium_buy(user=Depends(current_user)):
    price=int(db.setting('premium_price_stars',100)); days=int(db.setting('premium_days',30))
    if price <= 0 or days <= 0: raise HTTPException(400,'Premium tarif sozlanmagan.')
    min_req = int(user.get('min_premium_days_required') or 0)
    if min_req > 0 and days < min_req:
        raise HTTPException(400, f'Missiya qoidalarini buzganingiz sababli kamida {min_req} kunlik (3 oylik) Premium olishingiz kerak.')
    payload=f'premium:{user["telegram_id"]}:{secrets.token_urlsafe(12)}'
    db.execute('INSERT INTO payments(telegram_id,payload,currency,amount,days,status,created_at) VALUES(?,?,?,?,?,\'pending\',?)',
               (user['telegram_id'],payload,'XTR',price,days,int(time.time())))
    from aiogram.types import LabeledPrice
    await bot.send_invoice(chat_id=int(user['telegram_id']),title=f'Reklama Manager Premium — {days} kun',
        description=f'{days} kunlik Premium tarif',payload=payload,provider_token='',currency='XTR',prices=[LabeledPrice(label=f'Premium {days} kun',amount=price)])
    return {'ok':True,'message':'Telegram Stars invoice bot chatiga yuborildi.'}

@app.post('/api/promo/redeem')
async def promo_redeem(data: RedeemModel, user=Depends(current_user)):
    code=data.code.strip().upper()
    promo=db.one('SELECT * FROM promo_codes WHERE code=?',(code,))
    if not promo or promo['uses_left']<=0 or (promo['expires_at'] and promo['expires_at']<int(time.time())):
        raise HTTPException(400,'Promo kod yaroqsiz yoki muddati tugagan.')
    # Atomic decrement guarded by uses_left.
    with db._lock:
        c=db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            cur=c.execute('UPDATE promo_codes SET uses_left=uses_left-1 WHERE code=? AND uses_left>0 AND (expires_at=0 OR expires_at>?)',(code,int(time.time())))
            if cur.rowcount != 1:
                c.rollback(); raise HTTPException(400,'Promo kod allaqachon ishlatilgan yoki eskirgan.')
            c.execute('UPDATE users SET balance=balance+?,updated_at=? WHERE telegram_id=?',(promo['amount'],int(time.time()),user['telegram_id']))
            bal=c.execute('SELECT balance FROM users WHERE telegram_id=?',(user['telegram_id'],)).fetchone()['balance']
            c.execute('INSERT INTO transactions(telegram_id,kind,amount,balance_after,note,created_at) VALUES(?,?,?,?,?,?)',(user['telegram_id'],'promo',promo['amount'],bal,f'Promo kod {code}',int(time.time())))
            c.commit()
        finally: c.close()
    return {'ok':True,'credited':promo['amount']}

async def _deliver_memory_export(user) -> dict[str, Any]:
    """Create a consistent memory bundle and deliver it only to the requesting admin's bot chat."""
    archive = snapshot = staging_dir = None
    chunks: list[Path] = []
    sent_parts = 0
    try:
        archive, snapshot, staging_dir = admin_tools.build_memory_export_bundle()
        archive_size = archive.stat().st_size
        part_limit = 45 * 1024 * 1024
        if archive_size <= part_limit:
            chunks = [archive]
        else:
            with archive.open('rb') as src:
                part_no = 1
                while True:
                    data = src.read(part_limit)
                    if not data:
                        break
                    part = archive.with_name(f'{archive.stem}.part{part_no:03d}')
                    part.write_bytes(data)
                    chunks.append(part)
                    part_no += 1
        total_parts = len(chunks)
        for index, part in enumerate(chunks, start=1):
            caption = (f'Xotira eksporti · {index}/{total_parts}\n'
                       f'Vaqt: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}\n'
                       f'Fayl: {part.name} · {part.stat().st_size:,} bayt\n'
                       'SQLite snapshot + saqlanadigan papkalar birga jamlandi. '
                       + ('Bir nechta qism bo‘lsa, ularni tartib bilan birlashtiring.' if total_parts > 1 else ''))
            await bot.send_document(chat_id=int(user['telegram_id']), document=FSInputFile(part, filename=part.name), caption=caption)
            sent_parts += 1
        return {'ok': True, 'delivered_to': int(user['telegram_id']), 'size': archive_size, 'parts': total_parts, 'bundle': 'memory'}
    except Exception as exc:
        log.exception('Admin memory export failed')
        if sent_parts:
            try:
                await bot.send_message(int(user['telegram_id']), f'Xotira eksporti qisman yuborildi: {sent_parts}/{len(chunks)} qism. Qolgan qismlar xatolik sabab yuborilmadi.')
            except Exception:
                pass
        raise HTTPException(500, f'Xotira eksportini bot chatiga yuborib bo‘lmadi: {type(exc).__name__}')
    finally:
        for path in [snapshot, archive, *chunks]:
            if path:
                try:
                    path.unlink(missing_ok=True)
                except Exception:
                    log.warning('Could not remove temporary memory export part')
        if staging_dir:
            try:
                import shutil
                shutil.rmtree(staging_dir, ignore_errors=True)
            except Exception:
                log.warning('Could not remove memory export staging dir')


@app.post('/api/admin/memory/export')
async def admin_memory_export(user=Depends(admin_user)):
    return await _deliver_memory_export(user)


@app.post('/api/admin/database/export')
async def admin_database_export(user=Depends(admin_user)):
    return await _deliver_memory_export(user)


@app.post('/api/admin/broadcast/assets')
async def admin_broadcast_asset(content_type: str = Form(...), file: UploadFile = File(...), user=Depends(admin_user)):
    temp = None
    try:
        suffix = Path(file.filename or 'upload.bin').suffix.lower()
        temp = admin_tools.ASSETS / f'upload_{secrets.token_hex(8)}{suffix}'
        total = 0
        with temp.open('wb') as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk: break
                total += len(chunk)
                if total > admin_tools.MAX_ASSET:
                    raise HTTPException(413, 'Fayl 49 MB dan katta bo‘lishi mumkin emas.')
                out.write(chunk)
        if total <= 0: raise HTTPException(400, 'Bo‘sh fayl yuborildi.')
        saved = admin_tools.save_asset(file.filename or 'upload.bin', temp, content_type)
        return {'ok': True, 'asset_token': saved.name, 'name': file.filename or saved.name, 'size': total, 'content_type': content_type}
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    finally:
        if temp:
            try: temp.unlink(missing_ok=True)
            except Exception: pass
        await file.close()


@app.get('/api/admin/broadcasts/audience-count')
async def admin_broadcast_audience_count(audience: str = Query(..., pattern='^(all|premium|free|connected|unconnected)$'), user=Depends(admin_user)):
    return {'audience': audience, 'count': admin_tools.audience_count(audience)}


@app.post('/api/admin/broadcasts/preview')
async def admin_broadcast_preview(data: AdminBroadcastPreview, user=Depends(admin_user)):
    asset_path = None
    if data.asset_token:
        candidate = (admin_tools.ASSETS / Path(data.asset_token).name).resolve()
        if not candidate.exists() or candidate.parent != admin_tools.ASSETS.resolve():
            raise HTTPException(400, 'Preview media fayli topilmadi.')
        asset_path = str(candidate)
    if data.content_type == 'text' and not data.body.strip():
        raise HTTPException(400, 'Preview matni bo‘sh bo‘lmasligi kerak.')
    if data.content_type != 'text' and len(data.body) > 1024:
        raise HTTPException(400, 'Media caption 1024 belgidan oshmasligi kerak.')
    if data.content_type != 'text' and not asset_path:
        raise HTTPException(400, 'Preview uchun media fayl tanlang.')
    row = {'content_type': data.content_type, 'body': data.body, 'asset_path': asset_path, 'asset_name': data.asset_name}
    try:
        await admin_tools._send_one(bot, row, int(user['telegram_id']))
        return {'ok': True, 'sent_to': int(user['telegram_id'])}
    except Exception as exc:
        raise HTTPException(502, f'Telegram preview yuborilmadi: {type(exc).__name__}')


@app.post('/api/admin/broadcasts')
async def admin_broadcast_create(data: AdminBroadcastCreate, user=Depends(admin_user)):
    asset_path = None
    if data.asset_token:
        candidate = (admin_tools.ASSETS / Path(data.asset_token).name).resolve()
        if not candidate.exists() or candidate.parent != admin_tools.ASSETS.resolve():
            raise HTTPException(400, 'Yuklangan media fayl topilmadi yoki token noto‘g‘ri.')
        asset_path = str(candidate)
    try:
        result = admin_tools.create_broadcast(admin_id=int(user['telegram_id']), audience=data.audience,
            content_type=data.content_type, body=data.body, asset_path=asset_path,
            asset_name=data.asset_name, scheduled_at=data.scheduled_at)
        return {'ok': True, 'broadcast': result}
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get('/api/admin/broadcasts')
async def admin_broadcast_list(user=Depends(admin_user)):
    return {'items': admin_tools.list_broadcasts(50)}


@app.get('/api/admin/broadcasts/{broadcast_id}')
async def admin_broadcast_status(broadcast_id: int, user=Depends(admin_user)):
    row = admin_tools.get_broadcast(broadcast_id)
    if not row: raise HTTPException(404, 'Broadcast topilmadi.')
    return {'broadcast': row}


@app.post('/api/admin/broadcasts/{broadcast_id}/retry-failed')
async def admin_broadcast_retry_failed(broadcast_id: int, user=Depends(admin_user)):
    try:
        count = admin_tools.retry_failed_recipients(broadcast_id)
        if not count: raise HTTPException(409, 'Qayta yuboriladigan failed foydalanuvchi topilmadi.')
        return {'ok': True, 'retried': count}
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post('/api/admin/broadcasts/{broadcast_id}/cancel')
async def admin_broadcast_cancel(broadcast_id: int, user=Depends(admin_user)):
    row = admin_tools.get_broadcast(broadcast_id)
    if not row: raise HTTPException(404, 'Broadcast topilmadi.')
    if row['status'] in {'completed','cancelled'}: return {'ok': True, 'status': row['status']}
    previous_status = str(row['status'])
    db.execute("UPDATE admin_broadcasts SET status='cancelled',updated_at=?,finished_at=? WHERE id=?", (int(time.time()),int(time.time()),broadcast_id))
    db.execute("UPDATE admin_broadcast_recipients SET status='cancelled' WHERE broadcast_id=? AND status='pending'", (broadcast_id,))
    if previous_status != 'sending' and row.get('asset_path'):
        try: Path(row['asset_path']).unlink(missing_ok=True)
        except Exception: pass
    return {'ok': True, 'status': 'cancelled'}


@app.get('/api/admin/settings')
async def admin_settings(user=Depends(admin_user)):
    return {'settings':{r['key']:db.setting(r['key']) for r in db.all_rows('SELECT key FROM app_settings ORDER BY key')}}

def validate_admin_settings_patch(values: dict[str, Any]) -> dict[str, Any]:
    allowed = set(db.DEFAULT_SETTINGS.keys())
    unknown = set(values) - allowed
    if unknown:
        raise HTTPException(400, 'Noma’lum tizim sozlamasi: ' + ', '.join(sorted(unknown)))

    current = {key: db.setting(key, default) for key, default in db.DEFAULT_SETTINGS.items()}
    candidate = {**current, **values}
    bool_keys = {'premium_auto_remove_default', 'premium_reply_enabled', 'premium_final_ad_optional'}
    list_keys = {'free_allowed_types', 'premium_allowed_types'}
    valid_types = {'text', 'photo', 'video', 'audio', 'document', 'voice', 'animation', 'video_note'}

    for key, value in values.items():
        if key in bool_keys:
            if type(value) is not int or value not in (0, 1):
                raise HTTPException(400, f'«{key}» sozlamasi 0 yoki 1 bo‘lishi kerak.')
        elif key in list_keys:
            if (not isinstance(value, list)
                    or any(not isinstance(item, str) or item not in valid_types for item in value)
                    or len(set(value)) != len(value)):
                raise HTTPException(400, f'«{key}» uchun media formatlari ro‘yxati noto‘g‘ri.')
        elif key == 'bot_ad_text':
            if not isinstance(value, str) or len(value) > 500:
                raise HTTPException(400, 'Yakuniy reklama matni 500 belgidan oshmasin.')
        elif key == 'currency_name':
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 24:
                raise HTTPException(400, 'Balans birligi nomi 1–24 belgi bo‘lishi kerak.')
        else:
            if type(value) is not int or value < 0:
                raise HTTPException(400, f'«{key}» sozlamasi manfiy bo‘lmagan butun son bo‘lishi kerak.')

    for key in ('dm_trial_days', 'dm_free_daily_total', 'dm_trial_daily_total', 'dm_premium_daily_total',
                'dm_free_per_chat_daily', 'dm_trial_per_chat_daily', 'dm_premium_per_chat_daily',
                'dm_free_max_userbot_accounts', 'dm_trial_max_userbot_accounts', 'dm_premium_max_userbot_accounts'):
        if key in values and not 1 <= int(candidate[key]) <= 10000:
            raise HTTPException(400, f'«{key}» 1–10000 oralig‘ida bo‘lishi kerak.')
    if 'dm_trial_enabled' in values and candidate['dm_trial_enabled'] not in (0, 1):
        raise HTTPException(400, 'DM Trial faolligi 0 yoki 1 bo‘lishi kerak.')
    campaign_bounds = {
        'subscriber_campaign_price_per_member': (1, 1000000),
        'subscriber_campaign_retention_multiplier': (1, 10),
        'subscriber_campaign_shortage_remind_days': (1, 30),
        'subscriber_campaign_recheck_batch': (1, 50),
        'subscriber_campaign_recheck_interval_seconds': (300, 86400),
    }
    for key, (low, high) in campaign_bounds.items():
        if key in values and not low <= int(candidate[key]) <= high:
            raise HTTPException(400, f'«{key}» {low}–{high} oralig‘ida bo‘lishi kerak.')
    for key in ('dm_free_group_reply','dm_trial_group_reply','dm_premium_group_reply'):
        if key in values and candidate[key] not in (0,1):
            raise HTTPException(400, f'«{key}» 0 yoki 1 bo‘lishi kerak.')

    for key in ('min_cycle_minutes', 'min_group_delay_seconds', 'max_cycle_minutes',
                'max_group_delay_seconds', 'free_cycle_minutes', 'free_group_delay_seconds'):
        if int(candidate[key]) < 1:
            raise HTTPException(400, f'«{key}» kamida 1 bo‘lishi kerak.')
    if candidate['min_cycle_minutes'] > candidate['max_cycle_minutes']:
        raise HTTPException(400, 'Eng qisqa takrorlash oralig‘i eng uzun oraliqdan katta bo‘lishi mumkin emas.')
    if candidate['min_group_delay_seconds'] > candidate['max_group_delay_seconds']:
        raise HTTPException(400, 'Eng qisqa guruhlar tanaffusi eng uzun tanaffusdan katta bo‘lishi mumkin emas.')
    if not candidate['min_cycle_minutes'] <= candidate['free_cycle_minutes'] <= candidate['max_cycle_minutes']:
        raise HTTPException(400, 'Bepul tarifdagi takrorlash oralig‘i belgilangan eng qisqa va eng uzun qiymatlar orasida bo‘lsin.')
    if not candidate['min_group_delay_seconds'] <= candidate['free_group_delay_seconds'] <= candidate['max_group_delay_seconds']:
        raise HTTPException(400, 'Bepul tarifdagi guruhlar tanaffusi belgilangan oraliqda bo‘lsin.')
    if candidate['cycle_red_max'] > candidate['cycle_yellow_max']:
        raise HTTPException(400, 'Yuqori xavf chegarasi ogohlantirish chegarasidan katta bo‘lmasin.')
    if candidate['group_red_max'] > candidate['group_yellow_max']:
        raise HTTPException(400, 'Guruhlar orasidagi yuqori xavf chegarasi ogohlantirish chegarasidan katta bo‘lmasin.')
    return candidate

@app.put('/api/admin/settings')
async def admin_setting_update(data: AdminSetting, user=Depends(admin_user)):
    validate_admin_settings_patch({data.key: data.value})
    db.set_setting(data.key, data.value)
    return {'ok': True}

@app.put('/api/admin/settings/bulk')
async def admin_settings_bulk(data: AdminSettingsBulk, user=Depends(admin_user)):
    candidate = validate_admin_settings_patch(data.settings)
    with db._lock:
        conn = db._conn()
        try:
            conn.execute('BEGIN IMMEDIATE')
            for key in data.settings:
                conn.execute(
                    'INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                    (key, json.dumps(candidate[key], ensure_ascii=False))
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    return {'ok': True, 'updated': len(data.settings)}

@app.get('/api/admin/users')
async def admin_users(page: int = Query(default=1, ge=1), per_page: int = Query(default=50, ge=1, le=100), user=Depends(admin_user)):
    total=int(db.one('SELECT COUNT(*) AS n FROM users')['n'])
    offset=(page-1)*per_page
    items=db.all_rows('''SELECT u.telegram_id,u.username,u.first_name,CASE WHEN u.premium_until>? THEN 'premium' ELSE 'free' END AS plan,u.premium_until,u.balance,u.mission_violations,u.min_premium_days_required,u.created_at,
                         CASE WHEN a.telegram_id IS NULL THEN 0 ELSE 1 END AS connected,
                         (SELECT COUNT(*) FROM processes p WHERE p.telegram_id=u.telegram_id) AS processes
                         FROM users u LEFT JOIN accounts a ON a.telegram_id=u.telegram_id
                         ORDER BY u.created_at DESC LIMIT ? OFFSET ?''',(int(time.time()),per_page,offset))
    return {'items':items,'page':page,'per_page':per_page,'total':total,'pages':max(1,(total+per_page-1)//per_page)}

@app.patch('/api/admin/users/{uid}')
async def admin_user_update(uid: int, data: AdminUserUpdate, user=Depends(admin_user)):
    target=db.get_user(uid)
    if not target: raise HTTPException(404,'Foydalanuvchi topilmadi.')
    now=int(time.time())
    if data.revoke_premium:
        db.execute("UPDATE users SET premium_until=0,plan='free',auto_mission=0,updated_at=? WHERE telegram_id=?",(now,uid))
        db.create_notification(uid,'account','Premium bekor qilindi','Administrator sizning Premium tarifingizni olib tashladi.',dedupe_key=f'admin-revoke:{uid}:{now}')
    if data.premium_days is not None:
        if data.premium_days<0 or data.premium_days>3650: raise HTTPException(400,'Premium kuni 0–3650 orasida bo‘lsin.')
        until=now+data.premium_days*86400 if data.premium_days else 0
        db.execute('UPDATE users SET premium_until=?,plan=?,updated_at=? WHERE telegram_id=?',(until,'premium' if data.premium_days else 'free',now,uid))
    if data.balance_delta is not None:
        delta=round(float(data.balance_delta),2)
        if delta==0: raise HTTPException(400,'Summa 0 bo‘lishi mumkin emas.')
        cur_bal=round(float(target.get('balance') or 0.0),2)
        new_bal=round(max(0.0,cur_bal+delta),2) if delta<0 else round(cur_bal+delta,2)
        actual_delta=round(new_bal-cur_bal,2)
        db.execute('UPDATE users SET balance=?,updated_at=? WHERE telegram_id=?',(new_bal,now,uid))
        note=(str(data.balance_note or '').strip()[:160]) or ('Admin hisobdan yechdi' if delta<0 else 'Admin balansni to‘ldirdi')
        db.execute('INSERT INTO transactions(telegram_id,kind,amount,balance_after,note,created_at) VALUES(?,?,?,?,?,?)',(uid,'admin_adjustment',actual_delta,new_bal,note,now))
    if data.plan is not None:
        if data.plan not in ('free','premium'): raise HTTPException(400,'Tarif free yoki premium bo‘lishi kerak.')
        if data.plan == 'free': db.execute("UPDATE users SET premium_until=0,plan='free',auto_mission=0,updated_at=? WHERE telegram_id=?",(now,uid))
        elif target['premium_until'] <= now: db.execute("UPDATE users SET premium_until=?,plan='premium',updated_at=? WHERE telegram_id=?",(now+30*86400,now,uid))
    updated=db.get_user(uid)
    return {'ok':True,'balance':round(float((updated or {}).get('balance') or 0),2)}

@app.post('/api/admin/promos')
async def admin_promo_create(data: PromoCreate, user=Depends(admin_user)):
    code=''.join(secrets.choice(string.ascii_uppercase+string.digits) for _ in range(12))
    expires=int(time.time())+data.expires_days*86400
    db.execute('INSERT INTO promo_codes(code,amount,uses_left,expires_at,created_by,created_at) VALUES(?,?,?,?,?,?)',
               (code,data.amount,data.uses,expires,user['telegram_id'],int(time.time())))
    return {'ok':True,'code':code,'amount':data.amount,'uses':data.uses,'expires_at':expires}

@app.get('/api/admin/stats')
async def admin_stats(user=Depends(admin_user)):
    return {
      'users':db.one('SELECT COUNT(*) AS n FROM users')['n'],
      'premium_users':db.one('SELECT COUNT(*) AS n FROM users WHERE premium_until>?',(int(time.time()),))['n'],
      'connected_accounts':db.one('SELECT COUNT(*) AS n FROM accounts')['n'],
      'running_processes':db.one("SELECT COUNT(*) AS n FROM processes WHERE state='running'")['n'],
      'sent_messages':db.one("SELECT COUNT(*) AS n FROM deliveries WHERE state='sent'")['n'],
      'failed_messages':db.one("SELECT COUNT(*) AS n FROM deliveries WHERE state='failed'")['n'],
      'unknown_messages':db.one("SELECT COUNT(*) AS n FROM deliveries WHERE state='unknown'")['n'],
      'paid_payments':db.one("SELECT COUNT(*) AS n FROM payments WHERE status='paid'")['n'],
      'pending_payments':db.one("SELECT COUNT(*) AS n FROM payments WHERE status='pending'")['n'],
      'paid_stars':db.one("SELECT COALESCE(SUM(amount),0) AS n FROM payments WHERE status='paid' AND currency='XTR'")['n']
    }

@app.get('/api/admin/analytics')
async def admin_analytics(days: int = Query(default=14, ge=7, le=90), user=Depends(admin_user)):
    now = int(time.time())
    start = now - int(days) * 86400
    rows = db.all_rows("""SELECT strftime('%Y-%m-%d', d.updated_at, 'unixepoch', 'localtime') AS day,
                               SUM(CASE WHEN d.state='sent' THEN 1 ELSE 0 END) AS sent,
                               SUM(CASE WHEN d.state='failed' THEN 1 ELSE 0 END) AS failed,
                               SUM(CASE WHEN d.state='unknown' THEN 1 ELSE 0 END) AS unknown
                        FROM deliveries d WHERE d.updated_at>=?
                        GROUP BY day ORDER BY day""", (start,))
    by_day = {r['day']: r for r in rows}
    series = []
    for offset in range(days - 1, -1, -1):
        day = (datetime.now().date() - timedelta(days=offset)).isoformat()
        r = by_day.get(day, {})
        series.append({'day': day, 'sent': int(r.get('sent') or 0),
                       'failed': int(r.get('failed') or 0), 'unknown': int(r.get('unknown') or 0)})
    errors = db.all_rows("""SELECT p.telegram_id, d.group_id,
                                 COALESCE(MAX(d.group_title), CAST(d.group_id AS TEXT)) AS group_title,
                                 MAX(d.group_link) AS group_link,
                                 SUM(CASE WHEN d.state='failed' THEN 1 ELSE 0 END) AS failures,
                                 SUM(CASE WHEN d.state='unknown' THEN 1 ELSE 0 END) AS unknown_count,
                                 MAX(d.updated_at) AS last_at,
                                 (SELECT d2.error FROM deliveries d2 JOIN processes p2 ON p2.id=d2.process_id
                                  WHERE p2.telegram_id=p.telegram_id AND d2.group_id=d.group_id
                                    AND d2.state IN ('failed','unknown')
                                  ORDER BY d2.updated_at DESC,d2.id DESC LIMIT 1) AS last_error
                          FROM deliveries d JOIN processes p ON p.id=d.process_id
                          WHERE d.state IN ('failed','unknown')
                          GROUP BY p.telegram_id,d.group_id
                          ORDER BY (failures+unknown_count) DESC,last_at DESC LIMIT 30""")
    recent_replies = db.all_rows("""SELECT r.telegram_id,r.group_id,r.group_title,r.group_link,
                                         r.original_message_id,r.reply_message_id,r.reply_text,
                                         r.original_message_link,r.reply_message_link,r.created_at,
                                         p.name AS process_name
                                  FROM replies r LEFT JOIN processes p ON p.id=r.process_id
                                  ORDER BY r.created_at DESC LIMIT 25""")
    for row in recent_replies:
        if not row.get('original_message_link'):
            row['original_message_link'] = fallback_group_link(int(row['group_id']), int(row['original_message_id']))
        if not row.get('reply_message_link'):
            row['reply_message_link'] = fallback_group_link(int(row['group_id']), int(row['reply_message_id']))
    payment_rows = db.all_rows("""SELECT strftime('%Y-%m-%d', paid_at, 'unixepoch', 'localtime') AS day,
                                      SUM(amount) AS stars, COUNT(*) AS count
                               FROM payments WHERE status='paid' AND currency='XTR' AND paid_at>=? AND paid_at IS NOT NULL
                               GROUP BY day ORDER BY day""", (start,))
    payment_by_day = {r['day']: r for r in payment_rows}
    payment_series = []
    for offset in range(days - 1, -1, -1):
        day = (datetime.now().date() - timedelta(days=offset)).isoformat()
        r = payment_by_day.get(day, {})
        payment_series.append({'day': day, 'stars': int(r.get('stars') or 0), 'count': int(r.get('count') or 0)})
    plan_states = db.all_rows("SELECT state,COUNT(*) AS total FROM processes GROUP BY state ORDER BY state")
    return {'days': days, 'series': series, 'payment_series': payment_series, 'error_groups': errors,
            'recent_replies': recent_replies,
            'process_states': [{'state':r['state'],'total':int(r['total'])} for r in plan_states]}


# The bot's successful_payment handler performs payment activation.

def activate_stars_payment(payload: str, charge_id: str, payer_id: int | None = None):
    now=int(time.time())
    with db._lock:
        c=db._conn()
        try:
            c.execute('BEGIN IMMEDIATE')
            p=c.execute('SELECT * FROM payments WHERE payload=?',(payload,)).fetchone()
            if not p:
                c.rollback(); return False
            if payer_id is not None and int(p['telegram_id']) != int(payer_id):
                c.rollback(); return False
            if p['status']=='paid':
                c.commit(); return True
            if p['currency']!='XTR' or int(p['amount'])<=0 or int(p['days'])<=0:
                c.rollback(); return False
            u=c.execute('SELECT premium_until FROM users WHERE telegram_id=?',(p['telegram_id'],)).fetchone()
            if not u:
                c.rollback(); return False
            base=max(now,int(u['premium_until'] or 0))
            until=base+int(p['days'])*86400
            cur=c.execute("UPDATE payments SET status='paid',telegram_charge_id=?,paid_at=? WHERE payload=? AND status='pending'",(charge_id,now,payload))
            if cur.rowcount != 1:
                c.rollback(); return False
            c.execute("UPDATE users SET premium_until=?,plan='premium',updated_at=? WHERE telegram_id=?",(until,now,p['telegram_id']))
            c.commit()
            return True
        finally:
            c.close()
