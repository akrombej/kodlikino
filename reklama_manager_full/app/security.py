from __future__ import annotations
import asyncio, base64, hashlib, hmac, os, secrets, time
from dataclasses import dataclass
from typing import Any
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError, PhoneCodeExpiredError, PhoneCodeInvalidError, PasswordHashInvalidError
from . import db
from .qr import telegram_qr_data_uri

API_ID = int(os.getenv('TG_API_ID', '0') or '0')
API_HASH = os.getenv('TG_API_HASH', '')
BOT_TOKEN = os.getenv('BOT_TOKEN', '')


def _master_key() -> bytes:
    """Read the existing master key without forcing key rotation."""
    from .keyring import decode_master_key
    return decode_master_key(os.getenv('APP_MASTER_KEY', ''))



def _pin_key(pin: str, salt: bytes) -> bytes:
    if len(pin) < 8:
        raise ValueError('PIN kamida 8 belgidan iborat bo‘lsin.')
    return Scrypt(salt=salt, length=32, n=2**14, r=8, p=1).derive(pin.encode('utf-8'))


def encrypt_session(owner_id: int, tg_user_id: int, session_string: str, pin: str, phone: str, username: str | None):
    if len(pin) < 8:
        raise ValueError('PIN kamida 8 belgidan iborat bo‘lishi kerak.')
    aad = f'reklama-manager:{owner_id}:{tg_user_id}:session-v1'.encode()
    dek = AESGCM.generate_key(bit_length=256)
    session_nonce = secrets.token_bytes(12)
    session_cipher = AESGCM(dek).encrypt(session_nonce, session_string.encode(), aad)
    master_nonce = secrets.token_bytes(12)
    master_cipher = AESGCM(_master_key()).encrypt(master_nonce, dek, aad + b':worker')
    salt = secrets.token_bytes(16)
    pin_nonce = secrets.token_bytes(12)
    pin_cipher = AESGCM(_pin_key(pin, salt)).encrypt(pin_nonce, dek, aad + b':user-pin')
    return {
        'telegram_id': owner_id, 'tg_user_id': tg_user_id, 'tg_username': username,
        'phone_last4': phone[-4:], 'session_cipher': session_cipher, 'session_nonce': session_nonce,
        'dek_master_cipher': master_cipher, 'dek_master_nonce': master_nonce,
        'dek_pin_cipher': pin_cipher, 'dek_pin_nonce': pin_nonce, 'pin_salt': salt,
        'connected_at': int(time.time())
    }


def decrypt_session(account: dict) -> str:
    owner_id = int(account['telegram_id'])
    tg_user_id = int(account['tg_user_id'])
    aad = f'reklama-manager:{owner_id}:{tg_user_id}:session-v1'.encode()
    dek = AESGCM(_master_key()).decrypt(account['dek_master_nonce'], account['dek_master_cipher'], aad + b':worker')
    raw = AESGCM(dek).decrypt(account['session_nonce'], account['session_cipher'], aad)
    return raw.decode()


def verify_pin(account: dict, pin: str) -> bool:
    owner_id = int(account['telegram_id'])
    tg_user_id = int(account['tg_user_id'])
    aad = f'reklama-manager:{owner_id}:{tg_user_id}:session-v1'.encode()
    try:
        AESGCM(_pin_key(pin, account['pin_salt'])).decrypt(account['dek_pin_nonce'], account['dek_pin_cipher'], aad + b':user-pin')
        return True
    except Exception:
        return False


def hash_ticket(ticket: str) -> str:
    return hashlib.sha256(ticket.encode()).hexdigest()


def create_login_ticket(telegram_id: int, ttl: int = 900) -> str:
    token = secrets.token_urlsafe(32)
    db.execute('INSERT INTO login_tickets(token_hash,telegram_id,expires_at,used) VALUES(?,?,?,0)',
               (hash_ticket(token), telegram_id, int(time.time()) + ttl))
    return token


def ticket_owner(ticket: str, allow_used: bool = False) -> int | None:
    if not ticket or len(ticket) > 200:
        return None
    row = db.one('SELECT telegram_id,expires_at,used FROM login_tickets WHERE token_hash=?', (hash_ticket(ticket),))
    if not row or row['expires_at'] < int(time.time()) or (row['used'] and not allow_used):
        return None
    return int(row['telegram_id'])


def consume_ticket(ticket: str):
    db.execute('UPDATE login_tickets SET used=1 WHERE token_hash=?', (hash_ticket(ticket),))

@dataclass
class PendingLogin:
    owner_id: int
    client: TelegramClient
    phone: str
    phone_code_hash: str
    created_at: int
    state: str = 'code'
    code_attempts: int = 0
    password_attempts: int = 0
    resends: int = 0
    resend_available_at: int = 0
    sent_type_name: str = ''
    next_type_name: str = ''
    tg_user_id: int | None = None
    username: str | None = None
    auth_method: str = 'phone'
    qr_login: Any | None = None
    qr_expires_at: int = 0
    qr_status: str = ''
    qr_error: str = ''
    qr_task: asyncio.Task | None = None
    telegram_only: bool = True

class LoginManager:
    def __init__(self):
        self.pending: dict[str, PendingLogin] = {}

    @staticmethod
    def _make_client() -> TelegramClient:
        return TelegramClient(
            StringSession(), API_ID, API_HASH,
            device_model='Reklama Manager Desktop', system_version='Linux x86_64', app_version='1.5.9',
            timeout=20, connection_retries=1, request_retries=1, auto_reconnect=False,
        )

    @staticmethod
    def _qr_expiry(qr_login: Any) -> int:
        value = getattr(qr_login, 'expires', None)
        if value is None:
            return int(time.time()) + 30
        try:
            return int(value.timestamp())
        except Exception:
            return int(time.time()) + 30

    @staticmethod
    def _qr_image_data(url: str) -> str:
        return telegram_qr_data_uri(url)

    async def _close_pending(self, pending: PendingLogin, *, logout_if_authorized: bool = False):
        task = pending.qr_task
        if task and task is not asyncio.current_task() and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        try:
            if logout_if_authorized and pending.client.is_connected():
                # QR import may finish on Telegram's side just before the local
                # waiter updates `pending.state`. Check authorization itself so
                # abandoning/switching methods never leaves an orphaned login.
                authorized = False
                try:
                    authorized = await pending.client.is_user_authorized()
                except Exception:
                    authorized = pending.state in {'pin', 'password'}
                    if not authorized:
                        # When authorization status cannot be queried during a
                        # transient DC error, try log_out once; if the session
                        # is not authorized Telethon will reject and we disconnect.
                        try:
                            await pending.client.log_out()
                            return
                        except Exception:
                            pass
                if authorized:
                    await pending.client.log_out()
                else:
                    await pending.client.disconnect()
            else:
                await pending.client.disconnect()
        except Exception:
            try:
                await pending.client.disconnect()
            except Exception:
                pass

    async def _wait_qr_import(self, ticket: str, pending: PendingLogin):
        try:
            remaining = max(1, pending.qr_expires_at - int(time.time()))
            user = await pending.qr_login.wait(timeout=remaining)
            pending.tg_user_id = int(user.id)
            pending.username = getattr(user, 'username', None)
            phone = str(getattr(user, 'phone', '') or '')
            pending.phone = ('+' + phone.lstrip('+')) if phone else ''
            pending.state = 'pin'
            pending.qr_status = 'pin_required'
        except SessionPasswordNeededError:
            pending.state = 'password'
            pending.qr_status = 'password_required'
        except asyncio.TimeoutError:
            pending.state = 'qr_expired'
            pending.qr_status = 'expired'
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            name = type(exc).__name__
            if name in {'AuthTokenExpiredError', 'AuthTokenInvalidError'}:
                pending.state = 'qr_expired'
                pending.qr_status = 'expired'
            else:
                pending.state = 'qr_failed'
                pending.qr_status = 'failed'
                pending.qr_error = f'Telegram QR login xatosi: {name}. QR kodni yangilang yoki telefon orqali kiring.'

    async def start_qr(self, ticket: str):
        if not API_ID or not API_HASH:
            raise RuntimeError('TG_API_ID va TG_API_HASH konfiguratsiyasi kiritilmagan.')
        owner = ticket_owner(ticket)
        if not owner:
            raise ValueError('Login havolasi yaroqsiz yoki muddati tugagan. Botdan yangi havola oling.')
        old = self.pending.pop(ticket, None)
        if old:
            await self._close_pending(old, logout_if_authorized=True)
        client = self._make_client()
        try:
            await asyncio.wait_for(client.connect(), timeout=20)
            if not client.is_connected():
                raise ConnectionError('Telegram DC connection did not become ready')
            qr_login = await asyncio.wait_for(client.qr_login(), timeout=20)
            now = int(time.time())
            qr_data = self._qr_image_data(qr_login.url)
            pending = PendingLogin(
                owner_id=owner, client=client, phone='', phone_code_hash='', created_at=now,
                state='qr', auth_method='qr', qr_login=qr_login,
                qr_expires_at=self._qr_expiry(qr_login), qr_status='waiting',
            )
            self.pending[ticket] = pending
            pending.qr_task = asyncio.create_task(
                self._wait_qr_import(ticket, pending), name=f'qr-login-{hash_ticket(ticket)[:8]}'
            )
            return {
                'ok': True,
                'status': pending.qr_status,
                'qr_image': qr_data,
                'expires_at': pending.qr_expires_at,
                'expires_in': max(1, pending.qr_expires_at - now),
                'message': 'Telegram ilovasida Sozlamalar → Qurilmalar → Qurilmani ulash bo‘limidan QR kodni skaner qiling.',
            }
        except Exception:
            try:
                await asyncio.wait_for(client.disconnect(), timeout=3)
            except Exception:
                pass
            raise

    async def cancel_qr(self, ticket: str):
        """Stop only the QR attempt while preserving the login ticket for phone fallback."""
        pending = self.pending.get(ticket)
        if not pending or pending.auth_method != 'qr':
            return {'ok': True, 'cancelled': False}
        self.pending.pop(ticket, None)
        await self._close_pending(pending, logout_if_authorized=True)
        return {'ok': True, 'cancelled': True}

    def qr_status(self, ticket: str) -> dict[str, Any]:
        pending = self.pending.get(ticket)
        if not pending or pending.auth_method != 'qr':
            raise ValueError('QR login sessiyasi topilmadi. Yangi QR kod yarating.')
        if pending.state == 'qr' and pending.qr_expires_at <= int(time.time()):
            pending.state = 'qr_expired'
            pending.qr_status = 'expired'
        if pending.state == 'password':
            status = 'password_required'
        elif pending.state == 'pin':
            status = 'pin_required'
        elif pending.state == 'qr_expired':
            status = 'expired'
        elif pending.state == 'qr_failed':
            status = 'failed'
        else:
            status = 'waiting'
        return {'ok': True, 'status': status, 'message': pending.qr_error or ''}

    async def refresh_qr(self, ticket: str):
        pending = self.pending.get(ticket)
        if not pending or pending.auth_method != 'qr':
            raise ValueError('QR login sessiyasi topilmadi. Yangi login havolasini oling.')
        if pending.state == 'qr' and pending.qr_expires_at <= int(time.time()):
            # Do not rely on the browser's last status poll to mark expiry;
            # refresh remains correct even if the user taps at the boundary.
            pending.state = 'qr_expired'
            pending.qr_status = 'expired'
        if pending.state != 'qr_expired':
            raise ValueError('QR kod hali faol. Avval uning muddati tugashini kuting yoki loginni bekor qiling.')
        try:
            previous_task = pending.qr_task
            if previous_task and previous_task is not asyncio.current_task() and not previous_task.done():
                previous_task.cancel()
                await asyncio.gather(previous_task, return_exceptions=True)
            await asyncio.wait_for(pending.qr_login.recreate(), timeout=20)
            qr_data = self._qr_image_data(pending.qr_login.url)
            pending.qr_expires_at = self._qr_expiry(pending.qr_login)
            pending.created_at = int(time.time())
            pending.state = 'qr'
            pending.qr_status = 'waiting'
            pending.qr_error = ''
            pending.qr_task = asyncio.create_task(
                self._wait_qr_import(ticket, pending), name=f'qr-login-{hash_ticket(ticket)[:8]}'
            )
            now = int(time.time())
            return {
                'ok': True, 'status': 'waiting',
                'qr_image': qr_data,
                'expires_at': pending.qr_expires_at,
                'expires_in': max(1, pending.qr_expires_at - now),
                'message': 'Yangi QR kod tayyor. Telegram ilovasidan skaner qiling.',
            }
        except Exception as exc:
            pending.state = 'qr_failed'
            pending.qr_status = 'failed'
            pending.qr_error = f'QR kodni yangilash imkoni bo‘lmadi: {type(exc).__name__}.'
            raise RuntimeError(pending.qr_error) from exc

    @staticmethod
    def _code_type_name(value: Any) -> str:
        return type(value).__name__ if value is not None else ''

    @staticmethod
    def _delivery_label(type_name: str) -> str:
        labels = {
            'SentCodeTypeApp': 'Telegram ilovasidagi xizmat xabari (boshqa kirilgan qurilmangizni tekshiring)',
            'SentCodeTypeSms': 'SMS',
            'SentCodeTypeSmsPhrase': 'SMS orqali so‘z/ibora',
            'SentCodeTypeSmsWord': 'SMS orqali kod so‘zi',
            'SentCodeTypeCall': 'Telefon qo‘ng‘irog‘i',
            'SentCodeTypeFlashCall': 'Flash qo‘ng‘iroq',
            'SentCodeTypeMissedCall': 'O‘tkazib yuborilgan qo‘ng‘iroq',
            'SentCodeTypeEmailCode': 'Telegram hisobiga bog‘langan elektron pochta',
            'SentCodeTypeSetUpEmailRequired': 'Telegram talab qilgan elektron pochta sozlamasi',
            'SentCodeTypeFragmentSms': 'Fragment orqali tasdiqlash',
            'SentCodeTypeFirebaseSms': 'Telegram ilovasi talab qiladigan SMS tasdiqlash',
        }
        return labels.get(type_name, 'Telegram tanlagan tasdiqlash usuli')

    async def start(self, ticket: str, phone: str, telegram_only: bool = True):
        if not API_ID or not API_HASH:
            raise RuntimeError('TG_API_ID va TG_API_HASH konfiguratsiyasi kiritilmagan.')
        owner = ticket_owner(ticket)
        if not owner:
            raise ValueError('Login havolasi yaroqsiz yoki muddati tugagan. Botdan yangi havola oling.')
        raw_phone = str(phone or '').strip()
        if raw_phone.count('+') > 1 or ('+' in raw_phone and not raw_phone.startswith('+')):
            raise ValueError('Telefon raqami xalqaro formatda bo‘lsin. Masalan: +12025550123.')
        digits = ''.join(ch for ch in raw_phone if ch.isdigit())
        if not raw_phone.startswith('+') or not (7 <= len(digits) <= 15) or digits.startswith('0'):
            raise ValueError('Telefon raqamini davlat kodi bilan xalqaro E.164 formatida kiriting. Masalan: +12025550123 yoki +998901234567.')
        phone = '+' + digits
        old = self.pending.pop(ticket, None)
        if old:
            await self._close_pending(old, logout_if_authorized=True)
        client = self._make_client()
        try:
            # Keep the HTTP request bounded. Previously connect() ran outside
            # this cleanup block and could hang without a useful API response.
            try:
                await asyncio.wait_for(client.connect(), timeout=20)
            except asyncio.TimeoutError as exc:
                raise RuntimeError('Telegram DC serveriga ulanish 20 soniyada yakunlanmadi. Serverning Telegram tarmog‘iga chiqishini tekshiring.') from exc
            if not client.is_connected():
                raise ConnectionError('Telegram DC connection did not become ready')
            try:
                sent = await asyncio.wait_for(client.send_code_request(phone), timeout=35)
            except asyncio.TimeoutError as exc:
                raise RuntimeError('Telegram kod so‘rovi 35 soniyada javob bermadi. Telegram login xizmati yoki server tarmog‘ini tekshiring.') from exc
            sent_type = self._code_type_name(getattr(sent, 'type', None))
            if type(sent).__name__ == 'SentCodePaymentRequired':
                raise ValueError('Telegram bu raqam uchun login tasdiqlashiga rasmiy ilovada qo‘shimcha to‘lov talab qilmoqda. Ushbu bot pullik tasdiqlashni boshlamaydi.')
            if not getattr(sent, 'phone_code_hash', None):
                raise RuntimeError('Telegram kod yuborish bosqichini boshlamadi. Telefon formati, raqam holati yoki Telegram API cheklovini tekshiring.')
            now = int(time.time())
            next_type = self._code_type_name(getattr(sent, 'next_type', None))
            timeout = max(0, int(getattr(sent, 'timeout', 0) or 0))
            if sent_type == 'SentCodeTypeFirebaseSms':
                raise ValueError(
                    'Telegram bu raqam uchun Firebase SMS usulini tanladi. Bu usul faqat rasmiy mobil Telegram ilovasida ishlaydi. '
                    'Telegram ilovasining o‘zi orqali kirish uchun «QR kod orqali» usulidan foydalaning.'
                )
            if telegram_only and sent_type != 'SentCodeTypeApp':
                raise ValueError(
                    f'Telegram bu raqam uchun kodni Telegram ilovasiga emas, «{self._delivery_label(sent_type)}» usuliga yo‘naltirdi. '
                    'Faqat Telegram orqali kirish uchun boshqa qurilmangizda Telegram ilovasi ochiq ekanini tekshiring yoki «QR kod orqali» kiring.'
                )
            self.pending[ticket] = PendingLogin(
                owner, client, phone, sent.phone_code_hash, now,
                resend_available_at=now + timeout, sent_type_name=sent_type, next_type_name=next_type,
                telegram_only=bool(telegram_only),
            )
            if sent_type == 'SentCodeTypeApp':
                message = 'Tasdiqlash kodi Telegram ilovangizdagi rasmiy «Telegram» chatiga yuborildi.'
            else:
                message = f'Telegram tasdiqlash usulini tanladi: {self._delivery_label(sent_type)}.'
            return {
                'ok': True, 'sent_type': sent_type, 'next_type': next_type,
                'delivery_label': self._delivery_label(sent_type), 'timeout': timeout,
                'resend_after_seconds': timeout, 'message': message
            }
        except asyncio.TimeoutError as exc:
            try:
                await asyncio.wait_for(client.disconnect(), timeout=3)
            except Exception:
                pass
            raise RuntimeError('Telegram serveriga ulanish yoki kod so‘rash 35 soniyadan ortiq davom etdi. Serverning Telegram DC manzillariga chiqishi va tarmoqni tekshiring.') from exc
        except Exception:
            try:
                await asyncio.wait_for(client.disconnect(), timeout=3)
            except Exception:
                pass
            raise

    async def verify_code(self, ticket: str, code: str):
        p = self.pending.get(ticket)
        if not p or p.created_at < int(time.time()) - 900:
            raise ValueError('Login sessiyasi tugagan. Qaytadan kod yuboring.')
        p.code_attempts += 1
        if p.code_attempts > 5:
            await p.client.disconnect(); self.pending.pop(ticket,None)
            raise ValueError('Kod 5 marta noto‘g‘ri kiritildi. Botdan yangi login havolasi oling.')
        try:
            user = await p.client.sign_in(phone=p.phone, code=code.strip(), phone_code_hash=p.phone_code_hash)
            p.tg_user_id = int(user.id)
            p.username = getattr(user, 'username', None)
            p.state = 'pin'
            return {'ok': True, 'two_factor_required': False, 'pin_required': True, 'telegram_user_id': p.tg_user_id}
        except SessionPasswordNeededError:
            p.state = 'password'
            return {'ok': True, 'two_factor_required': True, 'pin_required': False, 'message': 'Ikki bosqichli himoya parolini kiriting.'}
        except (PhoneCodeInvalidError, PhoneCodeExpiredError) as e:
            raise ValueError('Kod noto‘g‘ri yoki muddati tugagan.') from e

    async def verify_password(self, ticket: str, password: str):
        p = self.pending.get(ticket)
        if not p or p.state != 'password':
            raise ValueError('2FA bosqichi topilmadi. Avval tasdiqlash kodini kiriting.')
        if p.created_at < int(time.time()) - 900:
            self.pending.pop(ticket, None)
            try: await p.client.disconnect()
            except Exception: pass
            raise ValueError('Login sessiyasi tugagan. Botdan yangi havola oling.')
        p.password_attempts += 1
        if p.password_attempts > 5:
            await p.client.disconnect(); self.pending.pop(ticket,None)
            raise ValueError('2FA paroli 5 marta xato kiritildi. Loginni qaytadan boshlang.')
        try:
            user = await p.client.sign_in(password=password)
            p.tg_user_id = int(user.id)
            p.username = getattr(user, 'username', None)
            if not p.phone:
                raw_phone = str(getattr(user, 'phone', '') or '')
                p.phone = ('+' + raw_phone.lstrip('+')) if raw_phone else ''
            p.state = 'pin'
            return {'ok': True, 'pin_required': True, 'telegram_user_id': p.tg_user_id}
        except PasswordHashInvalidError as e:
            raise ValueError('2FA paroli noto‘g‘ri.') from e

    async def finish(self, ticket: str, pin: str):
        p = self.pending.get(ticket)
        if not p or p.state != 'pin' or not p.tg_user_id:
            raise ValueError('Login hali yakunlanmagan.')
        if p.created_at < int(time.time()) - 900:
            self.pending.pop(ticket, None)
            try: await p.client.log_out()
            except Exception:
                try: await p.client.disconnect()
                except Exception: pass
            raise ValueError('Login sessiyasi tugagan. Botdan yangi havola oling.')
        session = p.client.session.save()
        phone = p.phone or ''
        data = encrypt_session(p.owner_id, p.tg_user_id, session, pin, phone, p.username)
        db.execute('''INSERT INTO accounts(telegram_id,tg_user_id,tg_username,phone_last4,session_cipher,session_nonce,
                   dek_master_cipher,dek_master_nonce,dek_pin_cipher,dek_pin_nonce,pin_salt,connected_at)
                   VALUES(:telegram_id,:tg_user_id,:tg_username,:phone_last4,:session_cipher,:session_nonce,
                   :dek_master_cipher,:dek_master_nonce,:dek_pin_cipher,:dek_pin_nonce,:pin_salt,:connected_at)
                   ON CONFLICT(telegram_id) DO UPDATE SET tg_user_id=excluded.tg_user_id,tg_username=excluded.tg_username,
                   phone_last4=excluded.phone_last4,session_cipher=excluded.session_cipher,session_nonce=excluded.session_nonce,
                   dek_master_cipher=excluded.dek_master_cipher,dek_master_nonce=excluded.dek_master_nonce,
                   dek_pin_cipher=excluded.dek_pin_cipher,dek_pin_nonce=excluded.dek_pin_nonce,pin_salt=excluded.pin_salt,
                   connected_at=excluded.connected_at''', data)
        # Replacing a Telegram login must not leave an older cached MTProto
        # client alive. Auto-subscribe validates get_me() before each join, but
        # dropping the cache here makes every userbot feature use the new session.
        try:
            await client_pool.close(p.owner_id)
        except Exception:
            pass
        db.execute(
            "UPDATE subscriber_campaign_members SET auto_rejoin_retry_after=0,auto_rejoin_last_error='',updated_at=? "
            "WHERE telegram_user_id=? AND is_active=0",
            (int(time.time()), int(p.owner_id)),
        )
        await p.client.disconnect()
        self.pending.pop(ticket, None)
        consume_ticket(ticket)
        return {'ok': True, 'telegram_user_id': p.tg_user_id, 'username': p.username, 'phone_last4': phone[-4:]}

    async def resend(self, ticket: str):
        p = self.pending.get(ticket)
        if not p:
            raise ValueError('Login sessiyasi topilmadi. Qaytadan boshlang.')
        now = int(time.time())
        if p.created_at < now - 900:
            raise ValueError('Login muddati tugagan. Botdan yangi havola oling.')
        if p.state != 'code':
            raise ValueError('Qayta kod faqat kod kiritish bosqichida so‘ralishi mumkin. Avvalgi bosqichni yakunlang.')
        if p.resends >= 3:
            raise ValueError('Kod qayta yuborish limiti tugadi. Telegram xavfsizlik limiti sabab yangi loginni biroz keyin boshlang.')
        wait_for = max(0, int(p.resend_available_at or 0) - now)
        if wait_for > 0:
            raise ValueError(f'Telegram keyingi kod yuborish usulini {wait_for} soniyadan keyin ochadi. Taymer tugashini kuting.')
        try:
            # Telegram requires auth.resendCode after the timeout returned by
            # auth.sendCode. Calling send_code_request again starts a new flow
            # and can invalidate/replace the previous code hash.
            from telethon.tl.functions.auth import ResendCodeRequest
            sent = await p.client(ResendCodeRequest(phone_number=p.phone, phone_code_hash=p.phone_code_hash))
        except Exception as exc:
            name = type(exc).__name__
            if name in {'SendCodeUnavailableError', 'PhoneCodeExpiredError'}:
                raise ValueError('Telegram bu raqam uchun boshqa kod yuborish usulini hozircha bermadi. Yangi loginni keyinroq boshlang yoki Telegramdagi mavjud qurilmangizni tekshiring.') from exc
            if name in {'PhoneNumberFloodError', 'PhonePasswordFloodError'}:
                seconds = int(getattr(exc, 'seconds', 0) or 0)
                raise ValueError(f'Telegram juda ko‘p kod so‘rovi bo‘lganini bildirdi. {seconds or 3600} soniya kuting.') from exc
            raise
        if type(sent).__name__ == 'SentCodePaymentRequired':
            raise ValueError('Telegram bu telefon raqami uchun pullik tasdiqlashni talab qildi. Bot avtomatik to‘lov qilmaydi; loginni rasmiy Telegram ilovasida yakunlang.')
        if not getattr(sent, 'phone_code_hash', None):
            raise ValueError('Telegram yangi kod bosqichini qaytarmadi. Loginni qaytadan boshlang.')
        p.phone_code_hash = sent.phone_code_hash
        p.resends += 1
        p.created_at = now
        p.sent_type_name = self._code_type_name(getattr(sent, 'type', None))
        p.next_type_name = self._code_type_name(getattr(sent, 'next_type', None))
        timeout = max(0, int(getattr(sent, 'timeout', 0) or 0))
        p.resend_available_at = now + timeout
        if p.sent_type_name == 'SentCodeTypeFirebaseSms':
            raise ValueError('Telegram Firebase SMS usulini tanladi; bu usul uchinchi tomon ilovasida ishlamaydi. «QR kod orqali» kiring.')
        if p.telegram_only and p.sent_type_name != 'SentCodeTypeApp':
            raise ValueError(
                f'Telegram keyingi usul sifatida «{self._delivery_label(p.sent_type_name)}» ni tanladi (Telegram ilovasi emas). '
                'Faqat Telegram orqali kirish uchun «QR kod orqali» usulidan foydalaning.'
            )
        message = ('Tasdiqlash kodi Telegram ilovangizdagi rasmiy «Telegram» chatiga yuborildi.'
                   if p.sent_type_name == 'SentCodeTypeApp' else
                   'Telegram keyingi tasdiqlash usulini ishga tushirdi.')
        return {
            'ok': True, 'sent_type': p.sent_type_name, 'next_type': p.next_type_name,
            'delivery_label': self._delivery_label(p.sent_type_name), 'timeout': timeout,
            'resend_after_seconds': timeout, 'message': message
        }

    async def cancel(self, ticket: str):
        p = self.pending.pop(ticket, None)
        if p:
            await self._close_pending(p, logout_if_authorized=True)
        consume_ticket(ticket)
        return {'ok': True}

    async def cleanup(self):
        now = int(time.time())
        for key, p in list(self.pending.items()):
            if p.created_at < now - 900:
                self.pending.pop(key, None)
                await self._close_pending(p, logout_if_authorized=True)

login_manager = LoginManager()

class ClientPool:
    def __init__(self):
        self.clients: dict[int, TelegramClient] = {}
        self.locks: dict[int, Any] = {}

    async def get(self, owner_id: int) -> TelegramClient:
        import asyncio
        if owner_id not in self.locks:
            self.locks[owner_id] = asyncio.Lock()
        async with self.locks[owner_id]:
            c = self.clients.get(owner_id)
            if c:
                try:
                    if c.is_connected() and await c.is_user_authorized():
                        return c
                except Exception:
                    pass
                self.clients.pop(owner_id, None)
                try: await c.disconnect()
                except Exception: pass
            acc = db.one('SELECT * FROM accounts WHERE telegram_id=?', (owner_id,))
            if not acc:
                raise ValueError('Telegram akkaunt ulanmagan.')
            session = decrypt_session(acc)
            c = TelegramClient(StringSession(session), API_ID, API_HASH, device_model='Reklama Manager Worker', app_version='1.0')
            await c.connect()
            if not await c.is_user_authorized():
                # Keep the encrypted row: deleting it here would destroy the
                # user's saved session record during a transient authorization
                # problem. A new login replaces it through ClientLoginManager.finish.
                await c.disconnect()
                raise ValueError('Telegram sessiyasi hozir avtorizatsiyadan o‘tmadi. Profil → Telegram akkaunt orqali qayta ulang; saqlangan yozuv o‘chirilmagan.')
            self.clients[owner_id] = c
            return c

    async def close(self, owner_id: int):
        c = self.clients.pop(owner_id, None)
        if c:
            try: await c.disconnect()
            except Exception: pass

    async def logout(self, owner_id: int) -> bool:
        # Revoke this application's Telegram authorization, not the user's other devices.
        import asyncio
        if owner_id not in self.locks:
            self.locks[owner_id] = asyncio.Lock()
        async with self.locks[owner_id]:
            c = self.clients.pop(owner_id, None)
            temporary = False
            if c is None:
                account = db.one('SELECT * FROM accounts WHERE telegram_id=?', (owner_id,))
                if not account:
                    return True
                c = TelegramClient(StringSession(decrypt_session(account)), API_ID, API_HASH,
                                   device_model='Reklama Manager', app_version='1.0')
                temporary = True
                try:
                    await c.connect()
                except Exception:
                    try: await c.disconnect()
                    except Exception: pass
                    return False
            try:
                result = await c.log_out()
                return bool(result)
            except Exception:
                return False
            finally:
                try:
                    if c.is_connected(): await c.disconnect()
                except Exception:
                    pass

    async def close_all(self):
        for owner_id in list(self.clients):
            await self.close(owner_id)

client_pool = ClientPool()


def validate_webapp_init_data(init_data: str) -> dict:
    """Validate Telegram Mini App initData using the official Bot-token HMAC flow."""
    if not BOT_TOKEN:
        raise ValueError('BOT_TOKEN sozlanmagan.')
    if not isinstance(init_data, str) or not init_data.strip():
        raise ValueError('Telegram Web App ma’lumoti kelmadi. Botdagi «Boshqaruv panelini ochish» tugmasi orqali qayta oching.')

    from urllib.parse import parse_qsl
    try:
        items = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except (TypeError, ValueError) as exc:
        raise ValueError('Telegram Web App ma’lumoti noto‘g‘ri formatda.') from exc
    if not items:
        raise ValueError('Telegram Web App ma’lumoti bo‘sh.')
    # Duplicate keys make the signed payload ambiguous; Telegram sends unique keys.
    keys = [key for key, _ in items]
    if len(keys) != len(set(keys)):
        raise ValueError('Telegram Web App ma’lumotida takroriy maydon bor.')
    pairs = dict(items)
    received_hash = pairs.pop('hash', None)
    if not received_hash or len(received_hash) != 64:
        raise ValueError('Telegram initData hash mavjud emas yoki noto‘g‘ri.')
    try:
        int(received_hash, 16)
        auth_date = int(pairs.get('auth_date', '0'))
    except (TypeError, ValueError) as exc:
        raise ValueError('Telegram Web App imzo yoki vaqt maydoni noto‘g‘ri.') from exc
    now = int(time.time())
    if auth_date <= 0 or auth_date > now + 60 or now - auth_date > 86400:
        raise ValueError('Telegram sessiyasi eskirgan. Web Appni qayta oching.')

    data_check_string = '\n'.join(f'{key}={value}' for key, value in sorted(pairs.items()))
    secret = hmac.new(b'WebAppData', BOT_TOKEN.encode('utf-8'), hashlib.sha256).digest()
    calculated = hmac.new(secret, data_check_string.encode('utf-8'), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash.lower()):
        raise ValueError('Telegram initData imzosi mos kelmadi. Bot tokeni va Web App manzilini tekshiring.')

    import json
    try:
        user = json.loads(pairs.get('user', '{}'))
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError('Telegram foydalanuvchi ma’lumoti o‘qilmadi.') from exc
    if not isinstance(user, dict) or not user.get('id'):
        raise ValueError('Telegram foydalanuvchi ID topilmadi.')
    return user
