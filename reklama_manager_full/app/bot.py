from __future__ import annotations
import os, time, uuid, logging
from pathlib import Path
from aiogram import Bot, Dispatcher, F, Router, BaseMiddleware
from aiogram.filters import Command, CommandStart
from aiogram.types import (Message, CallbackQuery, ChatMemberUpdated, InlineKeyboardMarkup, InlineKeyboardButton,
                           ReplyKeyboardMarkup, KeyboardButton, WebAppInfo)
from aiogram.enums import ContentType
from aiogram.exceptions import TelegramBadRequest
from . import db
from .security import BOT_TOKEN, create_login_ticket
from .public_url import normalize_public_app_url, valid_telegram_invite_url

APP_URL = normalize_public_app_url(os.getenv('APP_URL', ''))
log = logging.getLogger('reklama_manager.bot')
DATA_DIR = Path(os.getenv('MEDIA_DIR', str(Path(__file__).resolve().parent.parent / 'data' / 'media')))
MAX_MEDIA_BYTES = int(os.getenv('MAX_MEDIA_BYTES','20971520'))
DATA_DIR.mkdir(parents=True, exist_ok=True)

if not BOT_TOKEN:
    raise RuntimeError('BOT_TOKEN .env faylida sozlanmagan.')

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
router = Router()
dp.include_router(router)


class MandatorySubscriptionMiddleware(BaseMiddleware):
    """Block bot features for free users until a live campaign group is joined."""
    async def __call__(self, handler, event, data):
        user = data.get("event_from_user") or getattr(event, "from_user", None)
        if not user or getattr(user, "is_bot", False):
            return await handler(event, data)

        # These entry points must remain reachable so a user can satisfy the
        # mandatory group, open the campaign-management screen, or upgrade.
        if isinstance(event, Message):
            text = (event.text or "").strip()
            if text.startswith("/start") or text.startswith("/promo") or text == "Boshqaruv paneli" or event.successful_payment:
                return await handler(event, data)
        elif isinstance(event, CallbackQuery):
            if (event.data or "").startswith(("gatecheck:", "autosub:")):
                return await handler(event, data)

        from . import campaigns as campaign_service
        try:
            gate = await campaign_service.ensure_mandatory_group_access(bot, int(user.id))
        except Exception:
            logging.getLogger('reklama_manager.bot').exception('mandatory group gate failed')
            gate = {'allowed': False, 'reason': 'telegram_verification_error', 'campaign': None}
        if gate.get('allowed'):
            return await handler(event, data)

        campaign = gate.get('campaign')
        if isinstance(event, Message):
            if campaign:
                sent = await _send_subscription_gate(event, campaign)
                if not sent:
                    await event.answer('Hozircha sizga biriktiriladigan ochiq buyurtma topilmadi yoki Telegram a’zolik tekshiruvi bajarilmadi. /start orqali holatni yangilang.')
            else:
                await event.answer(
                    'Reklama Manager funksiyalaridan foydalanish uchun majburiy guruhga a’zo bo‘lish kerak. '
                    'Hozir sizga biriktiriladigan faol guruh topilmadi yoki Telegram a’zoligingizni tekshirib bo‘lmadi. '
                    '«Boshqaruv paneli» orqali buyurtmalar va Premium bo‘limini oching.'
                )
        elif isinstance(event, CallbackQuery):
            await event.answer(
                'Botdan foydalanish uchun majburiy guruhga a’zo bo‘lish shart. /start ni bosing.',
                show_alert=True
            )
        return None


router.message.middleware(MandatorySubscriptionMiddleware())
router.callback_query.middleware(MandatorySubscriptionMiddleware())


def main_keyboard():
    # The persistent reply keyboard only selects an action. The actual dashboard
    # is opened with an inline WebApp button, which provides Telegram initData.
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text='Boshqaruv paneli')]
    ], resize_keyboard=True, is_persistent=True)


def dashboard_markup():
    if not APP_URL:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='Boshqaruv panelini ochish', web_app=WebAppInfo(url=APP_URL))]
    ])


def connect_markup(ticket: str):
    if not APP_URL:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Akkauntni ulash', url=f'{APP_URL}/connect#{ticket}')]])


async def _send_dashboard_prompt(message: Message, text: str) -> bool:
    """Send the Web App button safely; never let a bad URL crash an update."""
    markup = dashboard_markup()
    if markup is None:
        await message.answer(
            text + '\n\nWeb App manzili sozlanmagan. Loyihani `bash start.sh` bilan ishga tushiring: havola avtomatik yaratiladi.'
        )
        return False
    try:
        await message.answer(text, reply_markup=markup)
        return True
    except TelegramBadRequest as exc:
        if 'BUTTON_URL_INVALID' not in str(exc).upper():
            raise
        log.error('Telegram rejected the configured Web App URL (BUTTON_URL_INVALID). Check Cloudflare URL and APP_URL in .env.')
        await message.answer(
            text + '\n\nTelegram Web App havolasini qabul qilmadi. `bash start.sh` bilan tunnelni qayta yarating: APP_URL o‘zi yangilanadi.'
        )
        return False


def campaign_gate_text(campaign: dict, telegram_user_id: int) -> str:
    title = str(campaign.get('chat_title') or 'majburiy guruh')
    preference = db.get_auto_sub_settings(int(telegram_user_id))
    if preference.get('auto_subscribe'):
        connected = bool(db.one('SELECT 1 FROM accounts WHERE telegram_id=?', (int(telegram_user_id),)))
        if connected:
            auto_note = (
                'Auto-obuna holati: YOQILGAN.\n'
                'Akkauntingiz ulangan, shuning uchun bot guruhga avtomatik qo‘shilishga urinadi. '
                'Chiqib ketsangiz va joy bo‘sh bo‘lsa, bot avtomatik qayta qo‘shilishga urinadi. '
                'Telegram vaqtincha cheklasa, bot kutib qayta urinadi.\n'
                'O‘zingiz qo‘shilmoqchi bo‘lsangiz, «Auto-obunani o‘chirish» tugmasini bosing.'
            )
        else:
            auto_note = (
                'Auto-obuna holati: YOQILGAN, lekin shaxsiy akkauntingiz ulanmagan.\n'
                'Hozircha bot qo‘sha olmaydi. Profil → Telegram akkaunt bo‘limida akkauntni ulang yoki guruhga o‘zingiz qo‘shiling. '
                'Ulangach, bo‘sh joy bo‘lsa bot avtomatik qayta qo‘shilishga urinadi.'
            )
    else:
        auto_note = (
            'Auto-obuna holati: O‘CHIRILGAN.\n'
            'Bot sizni avtomatik qo‘shmaydi va qayta qo‘shmaydi: guruhga o‘zingiz kiring. '
            'Bo‘shagan joy boshqa foydalanuvchiga beriladi. Qayta yoqish uchun «Auto-obunani yoqish» tugmasini bosing.'
        )
    return (
        f'«{title}» ga a’zo bo‘ling\n\n'
        'Botdan foydalanish uchun shu kanal yoki guruhga a’zo bo‘ling, so‘ng «Obunani tekshirish» tugmasini bosing.\n\n'
        + auto_note + '\n\n'
        'A’zolik faqat botdan foydalanish uchun kerak. Auto-obunani istalgan payt o‘chirishingiz mumkin.'
    )


def campaign_gate_markup(campaign: dict, telegram_user_id: int):
    username = str(campaign.get('chat_username') or '').strip().lstrip('@')
    invite_url = valid_telegram_invite_url(campaign.get('current_invite_link'))
    group_url = f'https://t.me/{username}' if (5 <= len(username) <= 32 and username[0].isalpha() and all(c.isalnum() or c == '_' for c in username)) else invite_url
    enabled = bool(db.get_auto_sub_settings(int(telegram_user_id)).get('auto_subscribe'))
    toggle_text = 'Auto-obunani o‘chirish' if enabled else 'Auto-obunani yoqish'
    toggle_action = 'autosub:off' if enabled else 'autosub:on'
    rows = []
    if group_url:
        rows.append([InlineKeyboardButton(text='Kanalga / guruhga obuna bo‘lish', url=group_url)])
    rows.extend([
        [InlineKeyboardButton(text='Obunani tekshirish', callback_data=f"gatecheck:{int(campaign['id'])}")],
        [InlineKeyboardButton(text=toggle_text, callback_data=toggle_action)],
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _send_normal_start(message: Message, payload: str = '', gate_notice: str = ''):
    u = message.from_user
    intro = ('Telegram akkauntingiz ulandi. Panelni ochib, ishni davom ettiring.'
             if payload == 'account_connected' else
             'Reklamani tayyorlang, guruhlarni to‘plamlarga ajrating va yuborishni bitta paneldan boshqaring.')
    auto_sub = db.get_auto_sub_settings(int(u.id))
    auto_note = (
        'Auto-obuna: yoqilgan.\n'
        'Akkauntingiz ulangan bo‘lsa, bot sizni majburiy guruhga o‘zi qo‘shadi va chiqib ketsangiz saqlanish muddatida qayta qo‘shishga urinadi. '
        'O‘chirish: Profil → Auto-obuna.'
        if auto_sub.get('auto_subscribe') else
        'Auto-obuna: o‘chirilgan.\n'
        'Majburiy guruhga o‘zingiz qo‘shilasiz, bot sizni qayta qo‘shmaydi. Bo‘shagan joy boshqa foydalanuvchiga beriladi.'
    )
    parts = [p for p in (gate_notice.strip(), intro, auto_note) if p]
    await message.answer('Reklama Manager\n\n' + '\n\n'.join(parts), reply_markup=main_keyboard())
    await _send_dashboard_prompt(message, 'Panelni ochish uchun tugmani bosing.')


async def _gate_membership(user_id: int, campaign: dict) -> bool:
    member = await bot.get_chat_member(int(campaign['chat_id']), int(user_id))
    from .campaigns import user_is_campaign_member
    return user_is_campaign_member(member)


async def _send_subscription_gate(message: Message, campaign: dict) -> bool:
    """Send only for a still-open slot and persist the message for later closure.

    `/start` and middleware prompts used to bypass the scheduler's prompt
    history. That left old Join buttons active after a target filled. This
    common path reserves/reuses one pending slot, checks the live target again,
    stores the Telegram message id, then closes it immediately if the final
    slot was filled while send_message was in flight.
    """
    from . import campaigns as campaign_service
    uid = int(message.from_user.id)
    cid = int(campaign.get('id') or 0)
    now = int(time.time())
    fresh = campaign_service.refresh_campaign_state(cid, now)
    if (not fresh or fresh.get('status') not in {'active', 'retaining'}
            or int(fresh.get('active_count') or 0) >= int(fresh.get('target_count') or 0)):
        campaign_service.clear_pending_gate(cid, uid)
        return False

    had_pending = campaign_service.has_pending_gate(cid, uid, now)
    reserved = campaign_service.mark_gate_prompted(cid, uid, now)
    if not reserved and not had_pending:
        return False

    # v17: no 72-hour cooldown. Reuse the active prompt instead of sending a
    # duplicate message on every /start.
    previous = db.one(
        "SELECT message_id FROM subscriber_gate_prompt_history WHERE campaign_id=? AND telegram_user_id=? "
        "AND status='active' ORDER BY id DESC LIMIT 1", (cid, uid)
    )
    if previous and int(previous.get('message_id') or 0):
        title = str(fresh.get('chat_title') or 'tanlangan kanal/guruh')
        try:
            await bot.edit_message_text(
                chat_id=uid, message_id=int(previous['message_id']),
                text=campaign_gate_text(fresh, uid),
                reply_markup=campaign_gate_markup(fresh, uid),
            )
            return True
        except Exception:
            # Message may have been deleted by the user; send a replacement below.
            pass

    # The reservation may have lost the final slot to a concurrent join.
    fresh = campaign_service.refresh_campaign_state(cid, int(time.time()))
    if (not fresh or fresh.get('status') not in {'active', 'retaining'}
            or int(fresh.get('active_count') or 0) >= int(fresh.get('target_count') or 0)
            or not campaign_service.has_pending_gate(cid, uid)):
        campaign_service.clear_pending_gate(cid, uid)
        return False

    title = str(fresh.get('chat_title') or 'tanlangan kanal/guruh')
    try:
        sent = await message.answer(
            campaign_gate_text(fresh, uid),
            reply_markup=campaign_gate_markup(fresh, uid),
        )
    except Exception:
        campaign_service.clear_pending_gate(cid, uid)
        raise
    campaign_service.record_gate_prompt_message(cid, uid, int(getattr(sent, 'message_id', 0) or 0), now)

    # Close this and all previous prompts if the last paid place was filled
    # during the network send operation.
    after_send = campaign_service.refresh_campaign_state(cid, int(time.time()))
    if (after_send and (after_send.get('status') not in {'active', 'retaining'}
            or int(after_send.get('active_count') or 0) >= int(after_send.get('target_count') or 0))):
        await campaign_service._close_campaign_prompts(bot, cid, int(time.time()))
    return True


@router.chat_member()
async def on_subscriber_campaign_membership(update: ChatMemberUpdated):
    """Update the ledger and immediately restore/refill a retention vacancy."""
    from . import campaigns as campaign_service
    try:
        notices = campaign_service.record_membership_update(update)
        await campaign_service._deliver_member_notices(bot, notices)
        # Auto-obuna applies to every recorded member of this mandatory group,
        # not only members currently counted toward the paid target. A gate-only
        # member can still have an open slot to return to while recruitment runs.
        leavers = [n for n in notices if n.get('kind') == 'leave']
        if leavers:
            now = int(time.time())
            # Rejoin an Auto-ON leaver first; if they opted out or the join fails,
            # the same queue recruits another eligible Auto-ON account for the slot.
            await campaign_service.process_auto_subscribe_queue(bot, now=now, limit=max(4, len(leavers) * 2))
            for item in leavers:
                uid = int(item['member_user_id'])
                state = db.get_auto_sub_settings(uid)
                if not state.get('auto_subscribe'):
                    continue
                current = db.one('SELECT is_active,auto_rejoin_last_error FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?',
                                 (int(item['campaign_id']), uid))
                if current and int(current.get('is_active') or 0):
                    continue
                # Another scheduler/worker may have atomically reserved this
                # same leaver and still be performing the MTProto join. Do not
                # send a premature manual-fallback message while that is in flight.
                if campaign_service.has_pending_gate(int(item['campaign_id']), uid, now):
                    continue
                # The preference remains ON; a transient Telegram restriction is
                # not treated as consent withdrawal. Keep the manual escape visible.
                from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
                rows = [[InlineKeyboardButton(text='Auto-obunani o‘chirish', callback_data='autosub:off')]]
                if item.get('group_link'):
                    rows.insert(0, [InlineKeyboardButton(text='Guruhga qo‘lda qo‘shilish', url=item['group_link'])])
                error_code = str((current or {}).get('auto_rejoin_last_error') or '')
                # The leave-notice sender already delivered the manual fallback
                # for disconnected accounts. Avoid sending the same prompt twice.
                if not item.get('account_connected'):
                    continue
                if error_code.startswith('AccountIdentityMismatch'):
                    reason_text = (
                        'Ulangan Telegram sessiyasining haqiqiy akkaunt ID’si botdan foydalangan profilingiz ID’siga mos kelmadi. '
                        'Shu sababli bot sizni qayta qo‘shilgan deb belgilamadi. Profil → Telegram akkaunt bo‘limida aynan shu bot profilingizga tegishli Telegram akkauntini ulang.'
                    )
                elif error_code.startswith('TargetIdentityMismatch'):
                    reason_text = 'Ulangan akkauntdagi guruh identifikatori buyurtmadagi guruh bilan mos kelmadi. Xavfsizlik uchun bot qo‘shilish va muvaffaqiyat xabarini to‘xtatdi; buyurtmadagi guruh havolasini tekshiring.'
                elif error_code.startswith(('MembershipMismatch', 'NotConfirmed')):
                    reason_text = 'Telegram tekshiruvlari bir-biriga mos kelmadi yoki a’zolik tasdiqlanmadi. Bot muvaffaqiyat deb yozmadi; Auto-obuna yoqilganicha qoladi va keyin qayta tekshiradi.'
                elif error_code.startswith('FloodWaitError'):
                    reason_text = 'Telegram vaqtinchalik FloodWait cheklovini berdi. Auto-obuna o‘chirilmagan; belgilangan kutish tugagach bot yana urinadi.'
                elif error_code.startswith(('UserBannedInChannelError', 'ChannelPrivateError')):
                    reason_text = 'Telegram akkauntingiz bu guruhga hozir qo‘shila olmayapti (blok yoki yopiq guruh cheklovi). Admin ruxsatini tekshiring yoki qo‘lda qo‘shiling.'
                elif error_code:
                    reason_text = f'Telegram qayta qo‘shishni rad etdi ({error_code.split(":", 1)[0]}). Auto-obuna o‘chirilmagan; bot qayta urinadi. Sessiyani Profil → Telegram akkaunt bo‘limida tekshiring.'
                else:
                    reason_text = 'Telegram avtomatik qayta qo‘shishga hozircha ruxsat bermadi. Auto-obuna o‘chirilmagan; bot keyingi tekshiruvlarda qayta urinadi.'
                try:
                    await bot.send_message(uid,
                        'Auto-obuna yoqilgan, lekin qayta qo‘shilish hali tasdiqlanmadi.\n\n'
                        + reason_text + '\n\nXohlasangiz, hozir guruhga qo‘lda qo‘shiling yoki Auto-obunani o‘chiring.',
                        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
                except Exception:
                    pass
    except Exception:
        import logging
        logging.getLogger('reklama_manager.bot').exception('Subscriber campaign membership update failed')


@router.my_chat_member()
async def on_rm_bot_membership(update: ChatMemberUpdated):
    """Detect bot demotion/removal so a paid order cannot silently keep recruiting."""
    try:
        chat_id = int(update.chat.id)
        new_member = update.new_chat_member
        status = getattr(new_member.status, 'value', new_member.status)
        rows = db.all_rows("SELECT * FROM subscriber_campaigns WHERE chat_id=? AND status IN ('active','retaining','error')", (chat_id,))
        now = int(time.time())
        for row in rows:
            post_ok = (not bool(row.get('active_post_enabled')) or row.get('chat_type') != 'channel' or status == 'creator' or bool(getattr(new_member, 'can_post_messages', False)))
            if status not in {'administrator','creator'} or not post_ok:
                reason = ('RM bot administratorlik huquqidan ayrildi yoki guruhdan chiqarildi.'
                          if status not in {'administrator','creator'} else
                          'RM botda kanalga post yuborish huquqi yo‘qoldi.')
                db.execute("UPDATE subscriber_campaigns SET status='error',last_error=?,next_post_at=0,post_lease_until=0,updated_at=? WHERE id=?", (reason,now,int(row['id'])))
                db.execute('DELETE FROM subscriber_gate_pending WHERE campaign_id=?',(int(row['id']),))
                try:
                    db.create_notification(int(row['telegram_id']), 'campaign', 'RM bot admin huquqini yo‘qotdi',
                        f"{row['name']}: {reason} Buyurtma xavfsizlik uchun to‘xtatildi. Profilingizdagi ulangan Telegram akkaunt orqali qayta tekshirib, «Davom ettirish»ni bosing.",
                        dedupe_key=f"campaign-bot-rights-lost:{row['id']}:{status}",created_at=now)
                    await bot.send_message(int(row['telegram_id']),
                        f"{row['name']}: {reason} Buyurtma vaqtincha to‘xtatildi. Ulangan Telegram akkauntingizni tekshiring va buyurtmada «Davom ettirish»ni bosing.")
                except Exception:
                    logging.getLogger('reklama_manager.bot').debug('campaign bot-rights alert delivery failed',exc_info=True)
            elif row.get('status') == 'error' and str(row.get('last_error') or '').startswith('RM bot'):
                # Rights are back, but require explicit resume so the owner sees and confirms recovery.
                try:
                    await bot.send_message(int(row['telegram_id']), f"{row['name']}: RM bot yana administrator. Buyurtmani davom ettirish uchun «Davom ettirish»ni bosing.")
                except Exception:
                    pass
    except Exception as exc:
        logging.getLogger('reklama_manager.bot').exception('RM bot membership state handler failed: %s', type(exc).__name__)


@router.message(CommandStart())
async def start(message: Message):
    u = message.from_user
    payload = (message.text or '').split(maxsplit=1)[1].strip() if len((message.text or '').split(maxsplit=1)) > 1 else ''
    db.register_user(u.id, u.username, u.first_name)
    from . import campaigns as campaign_service
    gate = await campaign_service.ensure_mandatory_group_access(bot, int(u.id))
    if not gate.get('allowed'):
        campaign = gate.get('campaign')
        if campaign:
            sent = await _send_subscription_gate(message, campaign)
            if not sent:
                await message.answer('Hozircha sizga biriktiriladigan ochiq buyurtma topilmadi yoki Telegram tekshiruvi vaqtincha bajarilmadi. Keyinroq qayta urinib ko‘ring.')
        else:
            reason = gate.get('reason')
            detail = ('Telegram a’zolik holatini tekshirib bo‘lmadi. Keyinroq qayta urinib ko‘ring.'
                      if reason == 'telegram_verification_error' else
                      'Siz uchun hozir faol majburiy guruh mavjud emas. Buyurtmalar bo‘limini tekshiring yoki Premium tarifini tanlang.')
            await message.answer(
                'Botdan foydalanish cheklangan.\n\n' + detail +
                '\n\nMajburiy guruhga a’zo bo‘lmaguncha asosiy funksiyalar ochilmaydi.',
                reply_markup=main_keyboard()
            )
            await _send_dashboard_prompt(message, 'Buyurtmalar yoki Premium bo‘limini ochish:')
        return
    notice = ('Majburiy guruh a’zoligingiz tasdiqlandi. ' if gate.get('reason') in {'verified_member', 'cached_member'} else '')
    await _send_normal_start(message, payload, notice)

@router.callback_query(F.data.startswith('gatecheck:'))
async def check_campaign_subscription(callback: CallbackQuery):
    try:
        campaign_id = int((callback.data or '').split(':', 1)[1])
        from . import campaigns as campaign_service
        campaign = campaign_service.refresh_campaign_state(campaign_id)
        if not campaign or campaign.get('status') not in {'active', 'retaining'} or not callback.message or callback.message.chat.type != 'private':
            await callback.answer('Buyurtma o‘zgargan yoki saqlanish muddati tugagan. /start ni qayta bosing.', show_alert=True)
            return
        if int(campaign.get('active_count') or 0) >= int(campaign.get('target_count') or 0):
            campaign_service.clear_pending_gate(campaign_id, int(callback.from_user.id))
            await callback.answer('Bu buyurtmaning maqsadi allaqachon to‘lgan. /start orqali boshqa ochiq majburiy guruh tekshiriladi.', show_alert=True)
            return
        if not campaign_service.has_pending_gate(campaign_id, int(callback.from_user.id)):
            existing = db.one('SELECT is_active FROM subscriber_campaign_members WHERE campaign_id=? AND telegram_user_id=?', (campaign_id, int(callback.from_user.id)))
            if not existing or not int(existing.get('is_active') or 0):
                await callback.answer('Bu buyurtma uchun faol obuna so‘rovi topilmadi. /start ni qayta bosing.', show_alert=True)
                return
        if not await _gate_membership(callback.from_user.id, campaign):
            await callback.answer('Hali a’zolik aniqlanmadi. Avval guruh/kanalga obuna bo‘ling.', show_alert=True)
            return
        accepted = campaign
        if campaign_service.has_pending_gate(campaign_id, int(callback.from_user.id)):
            accepted = campaign_service.record_start_gate_join(campaign_id, int(callback.from_user.id))
            if accepted is None:
                await callback.answer('Buyurtmadagi joy boshqa a’zo bilan to‘ldi. /start ni qayta bosing.', show_alert=True)
                return
        await campaign_service.close_user_campaign_prompt(bot, campaign_id, int(callback.from_user.id))
        if accepted and int(accepted.get('active_count') or 0) >= int(accepted.get('target_count') or 0):
            await campaign_service._close_campaign_prompts(bot, campaign_id, int(time.time()))
        await callback.answer('Obuna tasdiqlandi.')
        try:
            await callback.message.edit_text('A’zolik tasdiqlandi. Endi Reklama Manager’dan foydalanishingiz mumkin.')
        except Exception:
            pass
        await callback.message.answer('Reklama Manager\n\nObunangiz tasdiqlandi. Davom etishingiz mumkin.', reply_markup=main_keyboard())
        await _send_dashboard_prompt(callback.message, 'Boshqaruv panelini ochish:')
    except Exception as exc:
        await callback.answer('Obuna tekshiruvida xatolik. Keyinroq qayta urinib ko‘ring.', show_alert=True)
        import logging
        logging.getLogger('reklama_manager.bot').exception('campaign gate callback failed: %s', type(exc).__name__)


@router.message(F.text == 'Boshqaruv paneli')
async def open_dashboard(message: Message):
    # Opening the Web App shell is allowed so a blocked free user can reach
    # campaign management and Premium. Operational API calls remain gated.
    await _send_dashboard_prompt(message, 'Panelni Telegram ichida xavfsiz ochish uchun quyidagi tugmani bosing:')

@router.message(Command('promo'))
async def create_promo_command(message: Message):
    admin_ids = {int(x.strip()) for x in os.getenv('ADMIN_IDS','').split(',') if x.strip().isdigit()}
    if message.from_user.id not in admin_ids:
        await message.answer('Bu buyruq faqat admin uchun.')
        return
    try:
        amount=int((message.text or '').split(maxsplit=1)[1])
        if amount<=0 or amount>1000000: raise ValueError()
        code=''.join(__import__('secrets').choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(12))
        db.execute('INSERT INTO promo_codes(code,amount,uses_left,expires_at,created_by,created_at) VALUES(?,?,?,?,?,?)', (code,amount,1,int(time.time())+30*86400,message.from_user.id,int(time.time())))
        await message.answer(f'Promo kod yaratildi: <code>{code}</code>\nMiqdor: {amount} {db.setting("currency_name", "kredit")}\nFoydalanish: 1 marta',parse_mode='HTML')
    except Exception:
        await message.answer('Ishlatish: /promo 1000')

@router.callback_query(F.data.startswith('finish_text:'))
async def finish_text(callback: CallbackQuery):
    try:
        set_id = int(callback.data.split(':', 1)[1])
        row = db.one('SELECT * FROM text_sets WHERE id=? AND telegram_id=?', (set_id, callback.from_user.id))
        if not row:
            await callback.answer('To‘plam topilmadi.', show_alert=True)
            return
        items = db.get_text_items(set_id)
        if not items:
            await callback.answer('Avval kamida bitta xabar yuboring.', show_alert=True)
            return
        db.execute("UPDATE text_sets SET state='ready',collect_mode='text',updated_at=? WHERE id=?", (int(time.time()), set_id))
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(f'«{row["name"]}» xabarlar to‘plami saqlandi. ID: {set_id}. Web Appga qayting.', reply_markup=main_keyboard())
        await callback.answer('Saqlandi')
    except Exception as e:
        await callback.answer(f'Xatolik: {str(e)[:150]}', show_alert=True)


@router.callback_query(F.data.startswith('cancel_text:'))
async def cancel_text_collection(callback: CallbackQuery):
    try:
        set_id = int(callback.data.split(':', 1)[1])
        row = db.one('SELECT * FROM text_sets WHERE id=? AND telegram_id=?', (set_id, callback.from_user.id))
        if not row:
            await callback.answer('To‘plam topilmadi.', show_alert=True)
            return
        items = db.get_text_items(set_id)
        state = 'ready' if items else 'empty'
        db.execute("UPDATE text_sets SET state=?,collect_mode='text',updated_at=? WHERE id=?",
                   (state, int(time.time()), set_id))
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await callback.message.answer('Xabar qo‘shish bekor qilindi. Avvalgi saqlangan xabarlar o‘zgarmadi.')
        await callback.answer('Bekor qilindi')
    except Exception as exc:
        await callback.answer(f'Xatolik: {str(exc)[:120]}', show_alert=True)


def _message_file(message: Message):
    if message.photo:
        f = message.photo[-1]
        return f.file_id, f'photo_{f.file_unique_id}.jpg'
    for attr in ('video','audio','document','voice','animation','video_note'):
        obj = getattr(message, attr, None)
        if obj:
            ext = {'video':'.mp4','audio':'.mp3','voice':'.ogg','animation':'.mp4','video_note':'.mp4'}.get(attr,'')
            name = getattr(obj, 'file_name', None) or f'{attr}_{obj.file_unique_id}{ext}'
            return obj.file_id, name
    return None, None


@router.pre_checkout_query()
async def pre_checkout(query):
    payment = db.one('SELECT * FROM payments WHERE payload=? AND status=\'pending\'', (query.invoice_payload,))
    if not payment or payment['telegram_id'] != query.from_user.id or payment['currency'] != query.currency or payment['amount'] != query.total_amount:
        await query.answer(ok=False, error_message='To‘lov ma’lumotlari yaroqsiz.')
        return
    await query.answer(ok=True)

@router.message(F.successful_payment)
async def successful_payment(message: Message):
    sp = message.successful_payment
    from .main import activate_stars_payment
    ok = activate_stars_payment(sp.invoice_payload, sp.telegram_payment_charge_id, message.from_user.id)
    if ok:
        await message.answer('To‘lov muvaffaqiyatli. Premium faollashtirildi.', reply_markup=main_keyboard())
    else:
        await message.answer('To‘lov kelib tushdi, ammo holatini tasdiqlashda muammo yuz berdi. Admin bilan bog‘laning.')

@router.message()
async def collect_content(message: Message):
    user = message.from_user
    if not user or message.chat.type != 'private' or (message.text and message.text.startswith('/')):
        return
    db.register_user(user.id, user.username, user.first_name)
    collecting = db.one("SELECT * FROM text_sets WHERE telegram_id=? AND state='collecting' ORDER BY id DESC LIMIT 1", (user.id,))
    if not collecting:
        return
    plan = db.get_user(user.id)
    premium = db.user_is_premium(plan)
    allowed = db.setting('premium_allowed_types' if premium else 'free_allowed_types', ['text'])
    limit = int(db.setting('premium_max_messages_per_text' if premium else 'free_max_messages_per_text', 5 if premium else 1))
    items = db.get_text_items(collecting['id'])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='✓ Tugatdim', callback_data=f'finish_text:{collecting["id"]}')],
        [InlineKeyboardButton(text='Bekor qilish', callback_data=f'cancel_text:{collecting["id"]}')],
    ])
    if len(items) >= limit:
        await message.answer(
            f'Tarifingiz bo‘yicha bitta reklamada ko‘pi bilan {limit} ta xabar mumkin. '
            '«Tugatdim» tugmasini bosing yoki tarifni yangilang.', reply_markup=kb)
        return

    collect_mode = str(collecting.get('collect_mode') or 'text')
    if collect_mode == 'forward':
        if not premium:
            await message.answer('Forward xabar Premium tarifida mavjud.', reply_markup=kb)
            return
        origin = getattr(message, 'forward_origin', None)
        source_chat = getattr(origin, 'chat', None) if origin else None
        source_chat_id = getattr(source_chat, 'id', None) if source_chat else None
        source_message_id = getattr(origin, 'message_id', None) if origin else None
        # Telegram exposes a reusable source message ID for channel posts. User-origin
        # forwards and hidden sources cannot be faithfully forwarded by a userbot.
        if not source_chat_id or not source_message_id:
            legacy_chat = getattr(message, 'forward_from_chat', None)
            legacy_message_id = getattr(message, 'forward_from_message_id', None)
            source_chat_id = getattr(legacy_chat, 'id', None) if legacy_chat else None
            source_message_id = legacy_message_id
        if not source_chat_id or not source_message_id:
            await message.answer(
                'Bu forward manbasida qayta yuborish uchun zarur kanal/guruh va xabar ID mavjud emas. '
                'Ommaviy kanal postini Telegram’ning Forward amali bilan yuboring; matnni nusxalab jo‘natmang.',
                reply_markup=kb)
            return
        try:
            db.add_text_item(
                collecting['id'], 'forward', (message.text or message.caption or '')[:4000], None, None,
                parse_mode='plain', forward_chat_id=int(source_chat_id), forward_message_id=int(source_message_id))
        except Exception as exc:
            await message.answer(f'Forward xabarni saqlashda xato: {str(exc)[:160]}', reply_markup=kb)
            return
        count = len(db.get_text_items(collecting['id']))
        await message.answer(
            f'Forward xabar manbasi saqlandi: {count}/{limit}. Xabar asl manbasi bilan yuboriladi; '
            'reja ishlaganda manbaga kirish imkoni bo‘lishi kerak.', reply_markup=kb)
        return

    if collect_mode == 'format' and not premium:
        await message.answer('Botda formatli yozish Premium tarifida mavjud. Tarif holatini tekshiring.', reply_markup=kb)
        return

    raw_type = message.content_type.value if hasattr(message.content_type, 'value') else str(message.content_type)
    ctype = raw_type.lower()
    parse_mode = 'html' if collect_mode == 'format' else 'plain'
    path = None
    fname = None
    if ctype == 'text':
        if 'text' not in allowed:
            await message.answer('Matn formati tarifingizda ruxsat etilmagan.', reply_markup=kb)
            return
        if collect_mode == 'format':
            body = getattr(message, 'html_text', None) or message.text or ''
        else:
            body = message.text or ''
        content_type = 'text'
    else:
        content_type = 'photo' if ctype == 'photo' else ctype
        if content_type not in allowed:
            await message.answer(f'{content_type} formati tarifingizda ruxsat etilmagan.', reply_markup=kb)
            return
        file_id, fname = _message_file(message)
        if not file_id:
            await message.answer('Bu xabar turi hozircha qo‘llab-quvvatlanmaydi.', reply_markup=kb)
            return
        try:
            f = await bot.get_file(file_id)
            if f.file_size and int(f.file_size) > MAX_MEDIA_BYTES:
                await message.answer(f'Media fayl hajmi limitdan katta. Limit: {MAX_MEDIA_BYTES // (1024*1024)} MB.', reply_markup=kb)
                return
            ext = Path(fname).suffix or ''
            path = str(DATA_DIR / f'{uuid.uuid4().hex}{ext}')
            await bot.download_file(f.file_path, destination=path)
            body = (getattr(message, 'html_caption', None) if collect_mode == 'format' else message.caption) or message.caption or ''
        except Exception as e:
            try:
                if path: Path(path).unlink(missing_ok=True)
            except Exception: pass
            await message.answer(f'Media faylni saqlab bo‘lmadi: {str(e)[:150]}', reply_markup=kb)
            return
    try:
        db.add_text_item(collecting['id'], content_type, body, path, fname, parse_mode=parse_mode)
    except Exception as exc:
        try:
            if path: Path(path).unlink(missing_ok=True)
        except Exception: pass
        await message.answer(f'Xabarni bazaga saqlashda xato: {str(exc)[:150]}', reply_markup=kb)
        return
    new_count = len(db.get_text_items(collecting['id']))
    mode_label = 'Telegram formatlari saqlandi. ' if collect_mode == 'format' else ''
    await message.answer(
        f'{mode_label}Xabar qabul qilindi: {new_count}/{limit}. Yana yuboring yoki «Tugatdim»ni bosing.',
        reply_markup=kb)


async def start_bot_polling():
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

async def stop_bot():
    try:
        await bot.session.close()
    except Exception:
        pass


@router.callback_query(F.data.startswith('autosub:'))
async def toggle_auto_subscribe_cb(callback: CallbackQuery):
    uid = int(callback.from_user.id)
    action = (callback.data or '').split(':', 1)[1].strip()
    enable = action == 'on'
    db.register_user(uid, callback.from_user.username, callback.from_user.first_name)
    db.update_auto_sub_settings(uid, auto_subscribe=enable)
    if enable:
        # A user who manually re-enables the feature gets a fresh retry; a
        # previous permanent Telegram error must not become an invisible lock.
        db.execute(
            "UPDATE subscriber_campaign_members SET auto_join_blocked=0,auto_rejoin_retry_after=0,auto_rejoin_last_error='' "
            "WHERE telegram_user_id=? AND is_active=0",
            (uid,),
        )
        # A manual ON action immediately restores any eligible retention
        # membership instead of waiting for the periodic campaign worker.
        try:
            from . import campaigns as campaign_service
            await campaign_service.process_auto_subscribe_queue(bot, now=int(time.time()), limit=4)
        except Exception:
            logging.getLogger('reklama_manager.bot').exception(
                'Immediate Auto-obuna queue failed for user %s', uid
            )
    next_markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text=('Auto-obunani o‘chirish' if enable else 'Auto-obunani yoqish'),
            callback_data=('autosub:off' if enable else 'autosub:on'),
        )
    ]])
    try:
        prompt = db.one(
            "SELECT campaign_id FROM subscriber_gate_prompt_history WHERE telegram_user_id=? AND message_id=? AND status='active' ORDER BY id DESC LIMIT 1",
            (uid, int(getattr(callback.message, 'message_id', 0) or 0)),
        )
        if prompt:
            from . import campaigns as campaign_service
            campaign = campaign_service.refresh_campaign_state(int(prompt['campaign_id']), int(time.time()))
            if campaign and campaign.get('status') in {'active', 'retaining'}:
                await callback.message.edit_text(
                    campaign_gate_text(campaign, uid),
                    reply_markup=campaign_gate_markup(campaign, uid),
                    disable_web_page_preview=True,
                )
            else:
                await callback.message.edit_reply_markup(reply_markup=next_markup)
        else:
            await callback.message.edit_reply_markup(reply_markup=next_markup)
    except Exception:
        pass
    await callback.answer(
        'Auto-obuna yoqildi. Endi faol guruhlarga avtomatik qo‘shilasiz.' if enable
        else 'Auto-obuna o‘chirildi. Endi majburiy guruhlarga qo‘lda obuna bo‘lasiz.',
        show_alert=True,
    )
