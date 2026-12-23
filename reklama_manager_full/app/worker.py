from __future__ import annotations
import asyncio, os, time, logging, html
from pathlib import Path
from telethon import events
from telethon.tl.custom import Button
from telethon.errors import (FloodWaitError, SlowModeWaitError, ChatWriteForbiddenError, UserBannedInChannelError,
                             ChannelPrivateError, ChatAdminRequiredError, PeerIdInvalidError,
                             UserNotParticipantError)
from . import db
from .security import client_pool
from .bot import bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

log = logging.getLogger('reklama_manager.worker')
BOT_USERNAME = os.getenv('BOT_USERNAME', '').lstrip('@')

PERMANENT_GROUP_ERRORS = (ChatWriteForbiddenError, UserBannedInChannelError, ChannelPrivateError,
                          ChatAdminRequiredError, PeerIdInvalidError, UserNotParticipantError)

def telegram_message_link(chat, chat_id: int, message_id: int | None = None) -> str | None:
    """Build a Telegram message/chat link without inventing public usernames."""
    username = getattr(chat, 'username', None) if chat is not None else None
    if username:
        base = f"https://t.me/{username}"
        return f"{base}/{int(message_id)}" if message_id else base
    raw = str(int(chat_id))
    if raw.startswith('-100'):
        channel_id = raw[4:]
        # Telegram's private-post URL requires an actual message ID.
        if channel_id.isdigit() and message_id:
            return f"https://t.me/c/{channel_id}/{int(message_id)}"
    # For basic groups Telegram does not provide a universal public message URL.
    # Do not manufacture an invite link or unsupported numeric deep link.
    return None


class AccountSessionLost(RuntimeError):
    pass

class ProcessManager:
    def __init__(self):
        self.tasks: dict[int, asyncio.Task] = {}
        self.stop_events: dict[int, asyncio.Event] = {}
        self.reply_handlers: set[int] = set()
        self.start_lock = asyncio.Lock()

    async def start(self, process_id: int):
        async with self.start_lock:
            existing = self.tasks.get(process_id)
            if existing and not existing.done():
                return
            p = db.one('SELECT * FROM processes WHERE id=?', (process_id,))
            if not p:
                raise ValueError('Reja topilmadi.')
            premium = db.user_is_premium(db.get_user(int(p['telegram_id'])))
            max_running = int(db.setting('premium_max_processes' if premium else 'free_max_processes', 3 if premium else 1))
            other_running = db.one("SELECT COUNT(*) AS n FROM processes WHERE telegram_id=? AND state='running' AND id<>?", (p['telegram_id'], process_id))['n']
            if int(other_running) >= max_running:
                raise ValueError(f'Bir vaqtda ko‘pi bilan {max_running} ta reklama rejasi ishlashi mumkin.')
            acc = db.one('SELECT telegram_id FROM accounts WHERE telegram_id=?', (p['telegram_id'],))
            if not acc:
                raise ValueError('Avval Telegram akkauntni ulang.')
            groups = db.all_rows('SELECT * FROM group_set_items WHERE set_id=? ORDER BY id', (p['group_set_id'],))
            if not groups:
                raise ValueError('Guruhlar to‘plami bo‘sh.')
            text_set = db.one('SELECT state FROM text_sets WHERE id=? AND telegram_id=?',(p['text_set_id'],p['telegram_id']))
            items = db.get_text_items(p['text_set_id'])
            if not items or not text_set or text_set['state'] != 'ready':
                raise ValueError('Xabarlar to‘plami tayyor emas. Botda “Tugatdim” tugmasini bosing.')
            db.execute("UPDATE processes SET state='running',last_error=NULL,updated_at=? WHERE id=?", (int(time.time()), process_id))
            stop_event = asyncio.Event()
            self.stop_events[process_id] = stop_event
            self.tasks[process_id] = asyncio.create_task(self._run(process_id, stop_event), name=f'process-{process_id}')

    async def stop(self, process_id: int, reason: str = 'Foydalanuvchi to‘xtatdi'):
        event = self.stop_events.get(process_id)
        if event:
            event.set()
        task = self.tasks.get(process_id)
        if task and not task.done():
            try:
                await asyncio.wait_for(task, timeout=10)
            except asyncio.TimeoutError:
                task.cancel()
                try: await task
                except asyncio.CancelledError: pass
        db.execute("UPDATE processes SET state='stopped',last_error=?,updated_at=? WHERE id=? AND state='running'", (reason, int(time.time()), process_id))
        self.tasks.pop(process_id, None)
        self.stop_events.pop(process_id, None)

    async def stop_user(self, owner_id: int, reason: str = 'Akkaunt uzildi'):
        ids = [x['id'] for x in db.all_rows("SELECT id FROM processes WHERE telegram_id=? AND state='running'", (owner_id,))]
        for pid in ids:
            await self.stop(pid, reason)

    async def restore(self):
        rows = db.all_rows("SELECT id,telegram_id,current_cycle FROM processes WHERE state='running'")
        for row in rows:
            pid = int(row['id'])
            # A process may have been killed after Telegram accepted a message but
            # before its message_id was committed. Never replay that item blindly.
            inflight = db.all_rows("SELECT id,state FROM deliveries WHERE process_id=? AND cycle_no=? AND state IN ('sending','unknown','pending')",
                                   (pid, int(row['current_cycle'])))
            if inflight:
                db.execute("UPDATE deliveries SET state='unknown',error=?,updated_at=? WHERE process_id=? AND cycle_no=? AND state='sending'",
                           ('Server uzilishi sabab yuborish natijasi noaniq; takroriy yuborish xavfini oldini olish uchun tekshirish talab qilinadi.', int(time.time()), pid, int(row['current_cycle'])))
                db.execute("UPDATE deliveries SET state='failed',error=?,updated_at=? WHERE process_id=? AND cycle_no=? AND state='pending'",
                           ('Server uzilishi vaqtida Telegram kutish javobi kutilayotgan edi. Reja avtomatik davom ettirilmadi.', int(time.time()), pid, int(row['current_cycle'])))
                reason = 'Server uzilgan paytda xabar yuborish yoki Telegram kutish javobi kutilayotgan edi. Takroriy reklama xavfini oldini olish uchun reja avtomatik davom ettirilmadi. Yetkazish tarixini tekshiring.'
                db.execute("UPDATE processes SET state='error',last_error=?,updated_at=? WHERE id=?", (reason, int(time.time()), pid))
                try:
                    await bot.send_message(int(row['telegram_id']), f'Reja #{pid} avtomatik tiklanmadi. {reason}')
                except Exception:
                    pass
                continue
            try:
                await self.start(pid)
            except Exception as e:
                db.execute("UPDATE processes SET state='error',last_error=?,updated_at=? WHERE id=?", (str(e)[:500], int(time.time()), pid))
                db.create_notification(int(row['telegram_id']), 'process', 'Reja qayta ishga tushmadi',
                                       f'Reja #{pid}: {str(e)[:500]}', dedupe_key=f'process-restore-error:{pid}:{int(time.time())//60}')
                try:
                    await bot.send_message(int(row['telegram_id']), f'Reja #{pid} qayta ishga tushmadi: {str(e)[:700]}')
                except Exception:
                    pass

    async def _sleep_or_stop(self, event: asyncio.Event, seconds: float) -> bool:
        if seconds <= 0:
            return event.is_set()
        try:
            await asyncio.wait_for(event.wait(), timeout=seconds)
            return True
        except asyncio.TimeoutError:
            return False

    async def _setup_reply_handler(self, owner_id: int, client):
        if getattr(client, '_rm_reply_handler', False):
            return
        async def on_reply(event):
            try:
                reply_to = event.message.reply_to_msg_id
                if not reply_to:
                    return
                group_id = int(event.chat_id or 0)
                d = db.one('''SELECT d.process_id,p.name FROM deliveries d JOIN processes p ON p.id=d.process_id
                              WHERE p.telegram_id=? AND d.group_id=? AND d.message_id=? AND d.state='sent' LIMIT 1''',
                           (owner_id, group_id, int(reply_to)))
                if not d:
                    return
                text = event.raw_text or '[media javob]'
                chat = await event.get_chat()
                group_title = getattr(chat, 'title', None) or getattr(chat, 'username', None) or str(group_id)
                original_link = telegram_message_link(chat, group_id, int(reply_to))
                reply_link = telegram_message_link(chat, group_id, int(event.id))
                group_link = telegram_message_link(chat, group_id, int(reply_to)) or telegram_message_link(chat, group_id)
                inserted = db.insert_once('''INSERT OR IGNORE INTO replies(
                                  telegram_id,process_id,group_id,original_message_id,reply_message_id,reply_text,
                                  group_title,group_link,original_message_link,reply_message_link,created_at)
                              VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                           (owner_id,d['process_id'],group_id,int(reply_to),int(event.id),text[:3000],
                            group_title,group_link,original_link,reply_link,int(time.time())))
                if not inserted:
                    return
                # The notification points to the actual incoming reply message.
                # If Telegram cannot provide a valid message URL, use only a real
                # public group URL; never manufacture private invite links.
                action_url = reply_link or (telegram_message_link(chat, group_id) if chat else None)
                db.create_notification(
                    owner_id, 'reply', 'Sizga yangi reply',
                    f'{d["name"]} rejangizdagi {group_title} guruhiga javob keldi.',
                    action_url=action_url,
                    dedupe_key=f'reply:{d["process_id"]}:{group_id}:{int(event.id)}',
                    metadata={'process_id': int(d['process_id']), 'group_id': group_id,
                              'reply_message_id': int(event.id), 'original_message_id': int(reply_to)}
                )
                text_body = (f'💬 <b>Sizga yangi reply!</b>\n'
                             f'Reja: {html.escape(d["name"])}\n'
                             f'Guruh: {html.escape(group_title)}\n\n'
                             f'{html.escape(text[:1800])}')
                markup = None
                if action_url:
                    label = 'Xabarga o‘tish' if reply_link else 'Guruhga o‘tish'
                    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, url=action_url)]])
                await bot.send_message(owner_id, text_body, parse_mode='HTML',
                                       reply_markup=markup, disable_web_page_preview=True)
            except Exception:
                log.exception('Reply notification failed')
        client.add_event_handler(on_reply, events.NewMessage(incoming=True))
        setattr(client, '_rm_reply_handler', True)

    async def _send_item(self, client, group_id: int, item: dict):
        entity = await client.get_input_entity(int(group_id))
        ctype = item['content_type']
        body = item.get('text') or ''
        if ctype == 'forward':
            source_chat_id = item.get('forward_chat_id')
            source_message_id = item.get('forward_message_id')
            if not source_chat_id or not source_message_id:
                raise ValueError('Forward manbasining kanal yoki xabar ID si saqlanmagan.')
            source = await client.get_input_entity(int(source_chat_id))
            # Forward the original Telegram message, not a copied text/media payload.
            return await client.forward_messages(entity, int(source_message_id), from_peer=source)
        button_label = str(item.get('button_label') or '').strip()
        button_url = str(item.get('button_url') or '').strip()
        buttons = None
        if button_label and button_url:
            if not button_url.startswith('https://'):
                raise ValueError('Reklama knopkasi havolasi HTTPS bo‘lishi kerak.')
            buttons = [[Button.url(button_label[:64], button_url)]]
        parse_mode = 'html' if item.get('parse_mode') == 'html' else None
        if ctype in ('text', 'button'):
            return await client.send_message(entity, body or ' ', buttons=buttons, parse_mode=parse_mode)
        path = item.get('file_path')
        if not path or not Path(path).is_file():
            raise FileNotFoundError(f'Media fayl topilmadi: {path}')
        return await client.send_file(
            entity, path, caption=body or None, buttons=buttons, parse_mode=parse_mode,
            force_document=(ctype == 'document'),
            voice_note=(ctype == 'voice'),
            video_note=(ctype == 'video_note'),
        )

    async def _deliver_once(self, process: dict, client, cycle: int, group: dict, item_index: int, item: dict, stop_event: asyncio.Event):
        pid, gid = process['id'], int(group['group_id'])
        existing = db.one('SELECT * FROM deliveries WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?', (pid,cycle,gid,item_index))
        if existing and existing['state'] == 'sent':
            return 'sent'
        if existing and existing['state'] in ('sending','unknown'):
            db.execute("UPDATE deliveries SET state='unknown',error=?,updated_at=? WHERE id=?", ('Reja uzilib qolgani sabab yuborish natijasi noaniq; takroriy yuborishdan saqlanildi.', int(time.time()), existing['id']))
            return 'unknown'
        group_title = str(group.get('group_title') or gid)
        group_link = group.get('group_link')
        if not existing:
            db.execute('''INSERT OR IGNORE INTO deliveries(
                            process_id,cycle_no,group_id,item_index,state,group_title,group_link,updated_at)
                          VALUES(?,?,?,?, 'sending', ?, ?, ?)''',
                       (pid,cycle,gid,item_index,group_title,group_link,int(time.time())))
        else:
            db.execute("UPDATE deliveries SET state='sending',error=NULL,group_title=?,group_link=?,updated_at=? WHERE id=?",
                       (group_title,group_link,int(time.time()),existing['id']))
        while not stop_event.is_set():
            try:
                sent = await self._send_item(client, gid, item)
                db.execute("UPDATE deliveries SET state='sent',message_id=?,error=NULL,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",
                           (int(sent.id),int(time.time()),pid,cycle,gid,item_index))
                return 'sent'
            except FloodWaitError as e:
                db.execute("UPDATE deliveries SET state='pending',error=?,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",
                           (f'FloodWait: {e.seconds}s',int(time.time()),pid,cycle,gid,item_index))
                await self._sleep_or_stop(stop_event, max(1, int(e.seconds)))
                if stop_event.is_set():
                    return 'stopped'
                db.execute("UPDATE deliveries SET state='sending',error=NULL,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",
                           (int(time.time()),pid,cycle,gid,item_index))
            except PERMANENT_GROUP_ERRORS as e:
                db.execute("UPDATE deliveries SET state='failed',error=?,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",
                           (str(e)[:500],int(time.time()),pid,cycle,gid,item_index))
                if process['auto_remove']:
                    db.execute('DELETE FROM group_set_items WHERE set_id=? AND group_id=?', (process['group_set_id'],gid))
                return 'permanent_error'
            except Exception as e:
                if isinstance(e, SlowModeWaitError):
                    db.execute("UPDATE deliveries SET state='pending',error=?,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",(f'SlowMode: {e.seconds}s',int(time.time()),pid,cycle,gid,item_index))
                    await self._sleep_or_stop(stop_event,max(1,int(e.seconds)))
                    if stop_event.is_set(): return 'stopped'
                    db.execute("UPDATE deliveries SET state='sending',error=NULL,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",(int(time.time()),pid,cycle,gid,item_index))
                    continue
                if type(e).__name__ in {'AuthKeyUnregisteredError','AuthKeyDuplicatedError','AuthKeyNotFound','SessionRevokedError','UserDeactivatedBanError','UserDeactivatedError','UnauthorizedError'}:
                    db.execute("UPDATE deliveries SET state='failed',error=?,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",(str(e)[:400],int(time.time()),pid,cycle,gid,item_index))
                    return 'auth_error'
                if not isinstance(e, (ConnectionError, TimeoutError, OSError)):
                    db.execute("UPDATE deliveries SET state='failed',error=?,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",(str(e)[:500],int(time.time()),pid,cycle,gid,item_index))
                    return 'failed'
                # The server may have accepted the message before the connection dropped.
                db.execute("UPDATE deliveries SET state='unknown',error=?,updated_at=? WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?",
                           (f'Natija noaniq: {str(e)[:300]}',int(time.time()),pid,cycle,gid,item_index))
                return 'unknown'
        return 'stopped'

    async def _notify_group_problem(self, owner_id: int, process_name: str, group: dict, detail: str, state: str):
        title = html.escape(str(group.get('group_title') or group.get('group_id') or 'Guruh'))
        link = group.get('group_link')
        group_label = f'<a href="{html.escape(link, quote=True)}">{title}</a>' if link else title
        text = (f'⚠️ <b>Guruhda yuborish muammosi</b>\nReja: {html.escape(process_name)}\n'
                f'Guruh: {group_label}\nHolat: {html.escape(state)}\nSabab: {html.escape(str(detail)[:900])}')
        db.create_notification(owner_id, 'error', 'Rejada guruh xatoligi',
                               f'{process_name}: {group.get("group_title") or group.get("group_id")} — {state}. {str(detail)[:500]}',
                               action_url=link,
                               dedupe_key=f'process-error:{owner_id}:{process_name}:{group.get("group_id")}:{state}:{int(time.time())//300}')
        try:
            await bot.send_message(owner_id, text, parse_mode='HTML', disable_web_page_preview=True)
        except Exception:
            log.exception('Could not notify user about group delivery issue')

    async def _run(self, process_id: int, stop_event: asyncio.Event):
        p = db.one('SELECT * FROM processes WHERE id=?', (process_id,))
        if not p:
            return
        owner_id = int(p['telegram_id'])
        try:
            try:
                client = await client_pool.get(owner_id)
            except ValueError as e:
                if 'sessiyasi yaroqsiz' in str(e) or 'akkaunt ulanmagan' in str(e):
                    raise AccountSessionLost('Telegram akkaunt sessiyasi bekor qilingan yoki yaroqsiz bo‘lib qolgan.') from e
                raise
            # StringSession does not persist the full peer/access-hash cache.
            # Load dialogs after every worker start so get_input_entity can resolve saved groups.
            dialog_links = {}
            async for dialog in client.iter_dialogs():
                ent = getattr(dialog, 'entity', None)
                chat_id = int(getattr(dialog, 'id', 0) or 0)
                last_message = getattr(dialog, 'message', None)
                last_message_id = getattr(last_message, 'id', None) if last_message is not None else None
                link = telegram_message_link(ent, chat_id, int(last_message_id) if last_message_id else None)
                if chat_id:
                    dialog_links[chat_id] = link
                    # Telethon chat IDs and stored delivery IDs use the same marked peer ID.
            if p['reply_enabled']:
                await self._setup_reply_handler(owner_id, client)
            while not stop_event.is_set():
                p = db.one('SELECT * FROM processes WHERE id=?', (process_id,))
                if not p or p['state'] != 'running':
                    break
                groups = db.all_rows('SELECT * FROM group_set_items WHERE set_id=? ORDER BY id', (p['group_set_id'],))
                for group in groups:
                    group['group_link'] = dialog_links.get(int(group['group_id']))
                items = db.get_text_items(p['text_set_id'])
                if not groups or not items:
                    raise RuntimeError('Guruhlar yoki xabarlar to‘plami bo‘shab qolgan.')
                cycle = int(p['current_cycle']) + 1
                db.execute('UPDATE processes SET current_cycle=?,updated_at=? WHERE id=?', (cycle,int(time.time()),process_id))
                reported_group_issues = set()
                for group_index, group in enumerate(groups):
                    if stop_event.is_set(): break
                    skip_group = False
                    disclosure = None
                    ad = str(db.setting('bot_ad_text', 'Reklama Manager orqali joylashtirildi'))
                    if BOT_USERNAME:
                        ad = f'{ad}\nhttps://t.me/{BOT_USERNAME}'
                    for item_index, original_item in enumerate(items):
                        item = dict(original_item)
                        # Add the disclosure to the final message where Telegram's
                        # text/caption length limit permits; otherwise send it as the
                        # final separate message so the user's original content survives.
                        if p['final_ad_enabled'] and item_index == len(items) - 1:
                            body = item.get('text') or ''
                            combined = f'{body}\n\n{ad}' if body else ad
                            max_len = 4096 if item.get('content_type') == 'text' else (0 if item.get('content_type') == 'forward' else 1024)
                            if len(combined) <= max_len:
                                item['text'] = combined
                            else:
                                disclosure = {'content_type':'text','text':ad,'file_path':None}
                        result = await self._deliver_once(p, client, cycle, group, item_index, item, stop_event)
                        if result in ('unknown','permanent_error','failed','auth_error'):
                            if result in ('unknown','permanent_error','failed') and int(group['group_id']) not in reported_group_issues:
                                reported_group_issues.add(int(group['group_id']))
                                detail = db.one('SELECT error FROM deliveries WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?',
                                                (process_id,cycle,int(group['group_id']),item_index)) or {}
                                await self._notify_group_problem(owner_id, p['name'], group, detail.get('error') or result, result)
                            if result == 'auth_error':
                                raise AccountSessionLost('Telegram akkaunt sessiyasi bekor qilingan yoki yaroqsiz bo‘lib qolgan.')
                            if result == 'unknown':
                                raise RuntimeError(f'{group["group_title"]}: yuborish natijasi noaniq. Takroriy xabardan saqlanish uchun reja to‘xtatildi.')
                            if result == 'permanent_error' and not p['auto_remove']:
                                raise RuntimeError(f'{group["group_title"]}: yuborish huquqi yo‘q yoki guruh cheklangan. Free rejimda guruhni qo‘lda olib tashlang va rejani qayta boshlang.')
                            if result == 'permanent_error' and p['auto_remove']:
                                skip_group = True
                                break
                            if result == 'failed':
                                log.warning('Delivery failed process=%s group=%s index=%s', process_id, group['group_id'], item_index)
                                if item.get('content_type') == 'forward':
                                    raise RuntimeError('Forward manba posti Telegram’dan olinmadi yoki forward qilishga ruxsat yo‘q. Manbani tekshirib, rejani qayta boshlang.')
                        if stop_event.is_set(): break
                        # Small spacing between parts of one multi-message set.
                        if item_index < len(items)-1:
                            await self._sleep_or_stop(stop_event, 1.0)
                    if stop_event.is_set(): break
                    if skip_group:
                        continue
                    if disclosure is not None:
                        result = await self._deliver_once(p, client, cycle, group, len(items), disclosure, stop_event)
                        if result == 'auth_error':
                            raise AccountSessionLost('Telegram akkaunt sessiyasi bekor qilingan yoki yaroqsiz bo‘lib qolgan.')
                        if result in ('unknown', 'permanent_error', 'failed') and int(group['group_id']) not in reported_group_issues:
                            reported_group_issues.add(int(group['group_id']))
                            detail = db.one('SELECT error FROM deliveries WHERE process_id=? AND cycle_no=? AND group_id=? AND item_index=?',
                                            (process_id,cycle,int(group['group_id']),len(items))) or {}
                            await self._notify_group_problem(owner_id, p['name'], group, detail.get('error') or result, result)
                        if result == 'unknown':
                            raise RuntimeError(f'{group["group_title"]}: yakuniy ma’lumot yuborilishi noaniq.')
                        if result == 'permanent_error':
                            if p['auto_remove']:
                                db.execute('DELETE FROM group_set_items WHERE set_id=? AND group_id=?', (p['group_set_id'], int(group['group_id'])))
                                continue
                            raise RuntimeError(f'{group["group_title"]}: yakuniy ma’lumot yuborilmadi. Guruhni tekshiring.')
                    if group_index < len(groups)-1:
                        if await self._sleep_or_stop(stop_event, int(p['group_delay_seconds'])):
                            break
                if stop_event.is_set(): break
                if await self._sleep_or_stop(stop_event, int(p['cycle_minutes']) * 60):
                    break
            db.execute("UPDATE processes SET state='stopped',updated_at=? WHERE id=? AND state='running'", (int(time.time()),process_id))
        except asyncio.CancelledError:
            raise
        except AccountSessionLost as e:
            log.error('Account session lost for user %s', owner_id)
            db.execute("UPDATE processes SET state='error',last_error=?,updated_at=? WHERE telegram_id=? AND state='running'",(str(e),int(time.time()),owner_id))
            for other_pid, event in list(self.stop_events.items()):
                other=db.one('SELECT telegram_id FROM processes WHERE id=?',(other_pid,))
                if other and int(other['telegram_id'])==owner_id: event.set()
            await client_pool.close(owner_id)
            db.execute('DELETE FROM accounts WHERE telegram_id=?',(owner_id,))
            try: await bot.send_message(owner_id,'Telegram akkaunt sessiyasi yaroqsiz bo‘ldi. Barcha reklamalar rejalari to‘xtatildi. Akkauntni qayta ulang.')
            except Exception: pass
        except Exception as e:
            log.exception('Process %s stopped with error', process_id)
            db.execute("UPDATE processes SET state='error',last_error=?,updated_at=? WHERE id=?", (str(e)[:1000],int(time.time()),process_id))
            try: await bot.send_message(owner_id, f'Reja #{process_id} xatolik sababli to‘xtadi:\n{str(e)[:800]}')
            except Exception: pass
        finally:
            self.tasks.pop(process_id, None)
            self.stop_events.pop(process_id, None)

manager = ProcessManager()
