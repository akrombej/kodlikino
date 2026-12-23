"""Optional real-browser smoke tests for the Telegram Web App bootstrap and key clicks.

Requires the optional Playwright Python package and a local Chromium executable.
No Telegram credentials or network requests are used: Telegram WebApp/fetch are mocked.
"""
from __future__ import annotations
import os
import shutil
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML_PATH = ROOT / "app" / "static" / "index.html"
try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover - optional dependency
    sync_playwright = None

CHROMIUM = os.getenv("CHROMIUM_PATH") or shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")


@unittest.skipUnless(sync_playwright and CHROMIUM and os.getenv("RUN_BROWSER_SMOKE") == "1", "Set RUN_BROWSER_SMOKE=1 with Playwright/Chromium for optional browser smoke tests")
class FrontendRuntimeTests(unittest.TestCase):
    def test_bootstrap_and_standalone_campaign_and_dm_controls_remain_interactive(self):
        html = HTML_PATH.read_text(encoding="utf-8")
        html = html.replace(
            '<script src="https://telegram.org/js/telegram-web-app.js"></script>',
            r'''<script>
              window.Telegram={WebApp:{
                initData:"query_id=test&user=%7B%22id%22%3A123%7D&hash=test",
                initDataUnsafe:{user:{id:123,first_name:"Smoke Test"}},
                ready(){},expand(){},openLink(url){window.__openedLink=url;},openTelegramLink(url){window.__shared=url;},close(){},
              }};
              window.confirm=()=>true;
              window.__openedLink='';
              window.__connectNavigation='';
              window.__RM_CONNECT_NAVIGATE=(url)=>{window.__connectNavigation=url;};
              window.__requests=[];
              window.__autoClockStatus={ok:true,enabled:false,pending_restore:false,connected:true,premium:true,font_style:'sans_bold',time_format:'24h',timezone:'Asia/Tashkent',last_applied_at:0,applied:false,last_error:null,next_retry_at:0,operation_state:'idle',busy:false,styles:[]};
              window.__autoClockPolls=0;window.__dropNextAutoClockPut=false;
              window.__dmRules=[];window.__dmSettings={personal_enabled:0,personal_daily_limit:3,personal_text:'standart javob',personal_reply_to:1};
              const demoCampaign={id:1,name:'Smoke Campaign',chat_id:-100999,chat_title:'Smoke Group',chat_username:'smoke_group',is_start_gate:true,target_count:10,active_count:2,unique_joined:2,remaining:8,progress_percent:20,status:'active',retention_days:3,retention_started_at:0,retention_remaining_seconds:null,active_post_enabled:false,active_interval_hours:24,last_error:null};
              window.fetch=async (url,opts)=>{window.__requests.push({url:String(url),method:(opts||{}).method||'GET',body:(opts||{}).body||null});if(String(url).includes('/api/auto-clock')&&(opts||{}).method==='PUT'&&window.__dropNextAutoClockPut){const patch=JSON.parse((opts||{}).body||'{}');window.__autoClockStatus={...window.__autoClockStatus,...patch,enabled:typeof patch.enabled==='boolean'?patch.enabled:window.__autoClockStatus.enabled,busy:true,operation_state:patch.enabled===true?'enabling':patch.enabled===false?'disabling':'updating'};window.__dropNextAutoClockPut=false;throw new Error('simulated network response loss');}return {ok:true,status:200,json:async()=>{
                const p=String(url);const method=(opts||{}).method||'GET';
                if(p.includes('/api/auto-clock')){
                  if(method==='PUT'){
                    const patch=JSON.parse((opts||{}).body||'{}');
                    window.__autoClockStatus={...window.__autoClockStatus,...patch,enabled:typeof patch.enabled==='boolean'?patch.enabled:window.__autoClockStatus.enabled,busy:true,operation_state:patch.enabled===true?'enabling':patch.enabled===false?'disabling':'updating'};
                    return window.__autoClockStatus;
                  }
                  if(window.__autoClockStatus.busy){
                    window.__autoClockPolls++;
                    window.__autoClockStatus={...window.__autoClockStatus,busy:false,operation_state:'idle',pending_restore:false,last_applied_at:Math.floor(Date.now()/1000),applied:true,last_error:null};
                  }
                  return window.__autoClockStatus;
                }
                if(p.includes('/api/mandatory-gate/check')) return {ok:true,allowed:true,reason:'no_active_mandatory_group',auto_subscribe:true,account_connected:true};
                if(p.includes('/api/subscriber-campaigns')&&p.includes('/check')) return {ok:true,bot_admin:true,bot_status:'administrator',owner_admin:true,owner_status:'creator',is_start_gate:true,campaign_status:'active',target:'https://t.me/smoke_group',message:'Start obuna talabi faol'};
                if(p.includes('/api/subscriber-campaigns')&&p.includes('/stats')) return {campaign:demoCampaign,active_members:2,unique_joined:2,join_events:2,left_members:0,retention_started_at:0,retention_days:3};
                if(p.includes('/api/subscriber-campaigns')&&method==='POST') return {ok:true,item:demoCampaign};
                if(p.includes('/api/subscriber-campaigns')&&method==='PATCH') return {ok:true,item:demoCampaign};
                if(p.includes('/api/subscriber-campaigns')&&method==='DELETE') return {ok:true};
                if(p.includes('/api/subscriber-campaigns')) return {items:[demoCampaign]};
                if(p.includes('/api/connect-ticket')&&method==='POST') return {ticket:'smoke-ticket',url:'/connect#smoke-ticket',expires_in:900};
                if(p.includes('/api/me')) return {user:{telegram_id:123,first_name:'Smoke Test',username:'smoke'},limits:{premium:false,max_groups_per_set:10,reply_available:false,personal_reply_available:true},account:{tg_user_id:987654,tg_username:'smoke_user',phone_last4:'1234',connected_at:1700000000},currency_name:'kredit',admin:true,promo_contact_url:'https://t.me/smoke_admin',admin_username:'smoke_admin'};
                if(p.includes('/api/account/status')) return {connected:true,verified:true,account:{tg_user_id:987654,tg_username:'smoke_user',phone_last4:'1234',connected_at:1700000000}};
                if(p.includes('/api/stats')) return {sent:0,failed:0,unknown:0,replies:0,groups_saved:0};
                if(p.includes('/api/notifications')) return {unread_count:0,items:[]};
                if(p.endsWith('/api/text-sets')&&method==='POST') return {id:77,ok:true};
                if(/\/api\/text-sets\/\d+$/.test(p)) return {item:{id:77,name:'Browser smoke',state:'empty'},messages:[]};
                if(p.includes('/api/text-sets')||p.includes('/api/group-sets')||p.includes('/api/processes')) return {items:[]};
                if(p.includes('/api/premium')) return {premium:false,premium_until:0,balance:120,currency_name:'kredit',price_stars:100,price_credits:100,days:30,features:[{title:'DM javoblari',description:'Kengaytirilgan shaxsiy avtomatik javoblar.'},{title:'Guruh reply',description:'Guruhdagi reply boshqaruvi.'}],comparison:[{title:'Kunlik DM',free:20,premium:300},{title:'Guruh reply',free:'Yo‘q',premium:'Bor'}]};
                if(p.includes('/api/dm/settings')&&method==='PUT'){Object.assign(window.__dmSettings,JSON.parse((opts||{}).body));return {ok:true,settings:window.__dmSettings,userbot_ready:true};}
                if(p.includes('/api/dm/test')) return {incoming:'test xabar',reply:'sinov javobi',matched:true,rule_matched:true,will_reply:true,match_reason_label:'Kalit so‘z qoidasi mos keldi',reply_as_reply:true,delay_min:1,delay_max:2,message:'Faqat simulyatsiya'};
                if(p.includes('/api/dm/rules')){
                  const idMatch=p.match(/\/api\/dm\/rules\/(\d+)/);const id=idMatch?Number(idMatch[1]):null;
                  if(method==='POST'){const item={...JSON.parse((opts||{}).body),id:window.__dmRules.length+1};window.__dmRules.push(item);return {ok:true,item};}
                  if(method==='PATCH'&&id){const item=window.__dmRules.find(x=>x.id===id);if(item)Object.assign(item,JSON.parse((opts||{}).body));return {ok:true,item};}
                  if(method==='DELETE'&&id){window.__dmRules=window.__dmRules.filter(x=>x.id!==id);return {ok:true};}
                  return {items:window.__dmRules,plan:{max_reply_rules:3}};
                }
                if(p.includes('/api/dm')) return {settings:window.__dmSettings,plan:{tier:'trial',daily_total:100,daily_used:0,daily_remaining:100,per_chat_daily:3,trial_available:false,group_reply_available:true,max_reply_rules:10},stats:{},dm_health:{last_reason_label:'Hali sabab qayd etilmagan',queue_counts:{}},reply_rules:window.__dmRules,mtproto_account:{connected:true,listener_ready:true,username:'smoke_user'}};
                return {items:[],unread_count:0};
              }};};
            </script>''',
            1,
        )
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=True,
                executable_path=CHROMIUM,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            try:
                page = browser.new_page(viewport={"width": 412, "height": 915})
                errors: list[str] = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.set_default_timeout(7000)
                html = html.replace("window.location.origin", "'https://panel.example'")
                html = html.replace('<head>', '<head><base href="https://panel.example/">', 1)
                page.set_content(html, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(450)

                self.assertEqual(errors, [], f"Runtime JavaScript errors: {errors}")
                self.assertEqual(page.locator("#quickText").evaluate("el => typeof el.onclick"), "function")

                page.locator("#quickText").click()
                self.assertTrue(page.locator("#v-texts").evaluate("el => el.classList.contains('active')"))

                page.locator('#nav button[data-view="home"]').click()
                page.locator('#quickGroups').click()
                self.assertTrue(page.locator("#v-groups").evaluate("el => el.classList.contains('active')"))

                page.locator('#nav button[data-view="profile"]').click()
                page.locator('[data-profile-open="account"]').click()
                self.assertTrue(page.locator('#connectBtn').is_visible())
                self.assertTrue(page.locator('#disconnectBtn').is_visible())
                page.locator('#profileBack').click()
                page.locator('[data-profile-open="autoclock"]').click()
                self.assertTrue(page.locator('#autoClockToggle').is_enabled())
                page.locator('#autoClockToggle').evaluate("el => { el.checked=true; el.dispatchEvent(new Event('change',{bubbles:true})); }")
                page.locator('#autoClockProgress').wait_for(state='visible')
                self.assertTrue(page.locator('#autoClockToggle').is_disabled())
                page.wait_for_function("window.__autoClockStatus.enabled===true && window.__autoClockStatus.busy===false", timeout=5000)
                self.assertEqual(len([x for x in page.evaluate('window.__requests') if x['url'].endswith('/api/auto-clock') and x['method']=='PUT']),1)
                self.assertFalse(page.locator('#autoClockToggle').is_disabled())
                page.locator('#autoClockToggle').evaluate("el => { el.checked=false; el.dispatchEvent(new Event('change',{bubbles:true})); }")
                page.locator('#autoClockProgress').wait_for(state='visible')
                page.wait_for_function("window.__autoClockStatus.enabled===false && window.__autoClockStatus.busy===false", timeout=5000)

                # If the server saved ON but the response is lost, refresh from server
                # state must win; the UI must not force the checkbox back to OFF.
                page.evaluate('window.__dropNextAutoClockPut=true')
                page.locator('#autoClockToggle').evaluate("el => { el.checked=true; el.dispatchEvent(new Event('change',{bubbles:true})); }")
                page.wait_for_function("window.__autoClockStatus.enabled===true && window.__autoClockStatus.busy===false", timeout=5000)
                self.assertTrue(page.locator('#autoClockToggle').is_checked())
                self.assertEqual(len([x for x in page.evaluate('window.__requests') if x['url'].endswith('/api/auto-clock') and x['method']=='PUT']),3)
                page.locator('#profileBack').click()
                page.locator("#profileAdBtn").click()
                self.assertTrue(page.locator("#v-subscriber-campaigns").evaluate("el => el.classList.contains('active')"))
                self.assertFalse(page.locator("#modal").evaluate("el => el.classList.contains('open')"))
                page.locator('[data-campaign-page="create"]').click()
                page.locator("#subscriberCampaignForm").wait_for()
                page.locator("#campaignName").fill("Browser campaign")
                page.locator("#campaignGroup").fill("https://t.me/smoke_group")
                page.locator("#campaignTarget").fill("10")
                page.locator("#campaignConsent").check()
                quote = page.locator('.campaign-quote').first
                self.assertEqual(quote.evaluate("el => getComputedStyle(el).display"), 'grid')
                self.assertEqual(quote.locator('.campaign-quote-label').evaluate("el => getComputedStyle(el).display"), 'block')
                self.assertEqual(quote.locator('.campaign-quote-price').evaluate("el => getComputedStyle(el).display"), 'block')
                self.assertEqual(page.locator('.campaign-actions').last.evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length"), 1)
                page.locator("#createSubscriberCampaign").click()
                page.wait_for_function("window.__requests.some(x => x.url.includes('/api/subscriber-campaigns') && x.method==='POST')")
                sent=page.evaluate("window.__requests.find(x => x.url.includes('/api/subscriber-campaigns') && x.method==='POST')")
                self.assertIn('Browser campaign', sent['body'])
                page.wait_for_timeout(400)
                page.locator('.campaign-card').wait_for()
                self.assertEqual(page.locator('[data-campaign-action="share"]').count(), 0)
                self.assertEqual(page.locator('[data-campaign-action="copy"]').count(), 0)
                page.locator('[data-campaign-action="check"]').click()
                self.assertIn('Start obuna talabi faol', page.locator('#subscriberCampaignContent').inner_text())
                page.locator('#backSubscriberCampaignCheck').click()
                page.locator('[data-campaign-action="stats"]').click()
                self.assertIn("Smoke Campaign", page.locator("#subscriberCampaignContent").inner_text())
                page.locator("#backSubscriberCampaigns").click()
                page.locator("#campaignBackToProfile").click()
                self.assertTrue(page.locator("#v-profile").evaluate("el => el.classList.contains('active')"))

                # Premium is reached through Profile, matching the supplied four-tab video.
                page.locator('#nav button[data-view="profile"]').click()
                page.locator('[data-profile-open="plan"]').click()
                page.locator('#openPremiumFromProfile').click()
                self.assertTrue(page.locator('#v-premium').evaluate("el => el.classList.contains('active')"))
                self.assertIn('DM javoblari', page.locator('#premiumCard').inner_text())
                self.assertIn('free va premium taqqoslash', page.locator('#premiumCard').inner_text().casefold())
                feature = page.locator('.premium-feature').first
                self.assertEqual(feature.locator('.premium-feature-title').evaluate("el => getComputedStyle(el).display"), 'block')
                self.assertEqual(feature.locator('.premium-feature-copy').evaluate("el => getComputedStyle(el).display"), 'block')
                self.assertEqual(feature.evaluate("el => getComputedStyle(el).flexDirection"), 'column')
                self.assertEqual(page.locator('.premium-feature-grid').evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length"), 1)

                # Admin contact opens the configured administrator chat; the admin CTA opens the admin view.
                page.locator('#nav button[data-view="profile"]').click()
                page.locator('#openAdminChatProfile').click()
                self.assertEqual(page.evaluate('window.__shared'), 'https://t.me/smoke_admin')
                page.locator('[data-profile-open="promo"]').click()
                page.locator('#promoContactBtn').click()
                self.assertEqual(page.evaluate('window.__shared'), 'https://t.me/smoke_admin')
                page.locator('#profileBack').click()
                page.locator('#openAdminFromProfile').click()
                self.assertTrue(page.locator('#v-admin').evaluate("el => el.classList.contains('active')"))

                page.locator("#notificationButton").click()
                self.assertIn("Bildirishnomalar", page.locator("#modalTitle").inner_text())
                page.locator("#modalClose").click()

                page.locator('#nav button[data-view="home"]').click()
                page.locator("#quickDM").click()
                self.assertTrue(page.locator("#v-dm").evaluate("el => el.classList.contains('active')"))
                page.wait_for_function("window.__requests.some(x => x.url.endsWith('/api/dm'))")
                page.wait_for_function("document.querySelector('#dmBuildMarker').textContent.includes('AUTO CLOCK')")
                self.assertIn('V26.0 · VIDEO-BASED', page.locator('#dmBuildMarker').inner_text())
                dm_advanced=page.locator('#v-dm details.dm-advanced')
                dm_advanced.nth(0).locator('summary').click()
                page.locator('#dmPersonalToggle').evaluate("el => { el.checked=true; el.dispatchEvent(new Event('change',{bubbles:true})); }")
                page.wait_for_function("window.__dmSettings.personal_enabled===true")
                self.assertTrue(any(x['url'].endswith('/api/dm/settings') and x['method']=='PUT' for x in page.evaluate('window.__requests')))
                dm_advanced.nth(1).locator('summary').click()  # open the schedule section
                page.locator('#dmScheduleEnabled').evaluate("el => { el.checked = true; el.dispatchEvent(new Event('change', {bubbles:true})); }")
                page.wait_for_function("window.__dmSettings.personal_schedule_enabled===true")
                page.locator('#dmScheduleMode').select_option('weekdays')
                page.wait_for_function("window.__dmSettings.personal_schedule_mode==='weekdays'")
                page.locator('#dmWorkStart').fill('08:30')
                page.locator('#dmWorkStart').dispatch_event('change')
                page.wait_for_function("window.__dmSettings.personal_work_start==='08:30'")
                page.locator('#dmWorkEnd').fill('17:30')
                page.locator('#dmWorkEnd').dispatch_event('change')
                page.wait_for_function("window.__dmSettings.personal_work_end==='17:30'")
                page.locator('#dmScheduleTimezone').fill('Asia/Tashkent')
                page.locator('#dmScheduleTimezone').dispatch_event('change')
                page.wait_for_function("window.__dmSettings.personal_timezone==='Asia/Tashkent'")
                page.locator('#dmGreetingsEnabled').evaluate("el => { el.checked=true; el.dispatchEvent(new Event('change',{bubbles:true})); }")
                page.wait_for_function("window.__dmSettings.personal_greetings_enabled===true")
                page.locator('#dmWorkReplyBtn').click()
                page.locator('#dmEditText').fill('Ish vaqtida xabaringizga javob beramiz.')
                page.locator('#dmSaveText').click()
                page.wait_for_function("window.__dmSettings.personal_work_reply==='Ish vaqtida xabaringizga javob beramiz.'")
                page.locator('#dmOffReplyBtn').click()
                page.locator('#dmEditText').fill('Hozir ish vaqtidan tashqaridamiz.')
                page.locator('#dmSaveText').click()
                page.wait_for_function("window.__dmSettings.personal_off_reply==='Hozir ish vaqtidan tashqaridamiz.'")
                page.locator('#dmGreetingReplyBtn').click()
                page.locator('#dmEditText').fill('Salomlashuv uchun maxsus javob.')
                page.locator('#dmSaveText').click()
                page.wait_for_function("window.__dmSettings.personal_greeting_reply==='Salomlashuv uchun maxsus javob.'")
                dm_advanced.nth(2).locator('summary').click()  # additional settings
                for value in ('1','3','0'):
                    page.locator(f'#dmDailyLimit [data-dm-limit=\"{value}\"]').click()
                    page.wait_for_function('(v)=>Number(window.__dmSettings.personal_daily_limit)===Number(v)', arg=value)
                # Selecting ∞ must remove only the per-chat cap and switch to
                # every-message mode; the account-wide tariff quota remains.
                self.assertEqual(page.evaluate('window.__dmSettings.personal_reply_mode'), 'every_message')
                unlimited_patch = page.evaluate("window.__requests.filter(x => x.url.endsWith('/api/dm/settings') && x.method==='PUT').map(x => JSON.parse(x.body)).find(x => x.personal_daily_limit===0)")
                self.assertEqual(unlimited_patch, {'personal_daily_limit': 0, 'personal_reply_mode': 'every_message'})
                self.assertEqual(page.locator('#dmReplyMode').input_value(), 'every_message')
                dm_advanced.nth(5).locator('summary').click()
                page.wait_for_function("document.querySelectorAll('.dm-pipeline-step').length===5")
                self.assertEqual(page.locator('.dm-pipeline-step').count(), 5)
                self.assertIn('Xabar qayergacha yetib bordi?', page.locator('#dmHealthCard').inner_text())
                page.locator('#dmAddRule').click()
                page.locator('#dmRuleTitle').fill('Narx haqida')
                page.locator('#dmRuleType').select_option('contains')
                page.locator('#dmRuleMatch').fill('narx')
                page.locator('#dmRuleReply').fill('Narxlar haqida ma’lumot.')
                page.locator('#dmSaveRule').click()
                page.wait_for_function("window.__dmRules.length===1")
                page.locator('.dm-rule').wait_for()
                self.assertIn('Narx haqida', page.locator('#dmRulesList').inner_text())
                page.locator("#dmTestPersonal").click()
                page.locator('#dmTestSample').fill('Narx qancha?')
                page.locator("#dmRunTest").click()
                self.assertIn("sinov javobi", page.locator("#dmTestResult").inner_text())
                page.locator("#modalClose").click()
                page.locator('.dm-rule-actions button').nth(1).click()
                page.wait_for_timeout(120)
                self.assertIn('O‘CHIQLI', page.locator('#dmRulesList').inner_text())

                page.locator('#nav button[data-view="home"]').click()
                page.locator('#quickText').click()
                page.locator("#addText").click()
                page.locator("#newTextName").fill("Browser smoke")
                page.locator("#createTextNow").click()
                page.locator('#composerTabs').wait_for()
                self.assertIn('AI bilan chiroyli qilish', page.locator('#modalContent').inner_text())
                page.locator('#modalClose').click()
                for width,height in [(320,720),(360,800),(390,844),(430,900),(768,1024),(1280,900)]:
                    page.set_viewport_size({'width':width,'height':height})
                    page.wait_for_timeout(35)
                    overflow=page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 1')
                    self.assertFalse(overflow, f'horizontal overflow at {width}px')
                self.assertEqual(errors, [], f"Runtime errors after clicks: {errors}")

                # Account connect is tested through the same-origin login URL
                # dispatch seam. The container browser policy blocks cross-page
                # navigation, so assert the exact URL and request instead.
                page.locator('#nav button[data-view="profile"]').click()
                page.locator('[data-profile-open="account"]').click()
                page.locator('#connectBtn').click()
                page.wait_for_function("window.__connectNavigation.includes('/connect#smoke-ticket')")
                self.assertEqual(
                    page.evaluate('window.__connectNavigation'),
                    'https://panel.example/connect#smoke-ticket',
                )
                self.assertTrue(any(
                    req['url'].endswith('/api/connect-ticket') and req['method']=='POST'
                    for req in page.evaluate('window.__requests')
                ))
                self.assertEqual(page.evaluate('window.__openedLink'), '')
                self.assertEqual(errors, [], f'Account connect runtime errors: {errors}')
            finally:
                browser.close()


    def test_connect_form_formats_us_number_and_resend_uses_server_delivery(self):
        html = (ROOT / "app" / "static" / "connect.html").read_text(encoding="utf-8")
        import re
        html = re.sub(r'<link[^>]+>', '', html)
        html = re.sub(r'<script[^>]+src=["\'][^"\']+["\'][^>]*></script>', '', html)
        html = html.replace(
            "const qs=new URLSearchParams(location.search),ticket=qs.get('ticket')||location.hash.slice(1),$=id=>document.getElementById(id);",
            "const qs=new URLSearchParams('ticket=smoke'),ticket='smoke',$=id=>document.getElementById(id);",
        )
        stub = ("<script>window.intlTelInput=(input,opts)=>({getNumber:()=>'',getSelectedCountryData:()=>({dialCode:'1'})});"
                "window.__loginRequests=[];window.fetch=async(url,options)=>{const data=JSON.parse(options.body);window.__loginRequests.push({url,body:data});return {ok:true,status:200,json:async()=>String(url).includes('/resend')?{ok:true,delivery_label:'SMS',next_type:'Telegram ilovasidagi xizmat xabari',resend_after_seconds:0,message:'Telegram keyingi usulni tanladi.'}:{ok:true,delivery_label:'Telegram ilovasidagi xizmat xabari',next_type:'SMS',resend_after_seconds:0,message:'Kod jarayoni boshlandi.'}};};</script>")
        html = html.replace('<script>\nconst qs=', stub + '<script>\nconst qs=', 1)
        # set_content() uses about:blank; the real page is served from a
        # same-origin HTTPS host, so give the browser harness that origin.
        html = html.replace("window.location.origin", "'https://panel.example'")
        html = html.replace('<head>', '<head><base href="https://panel.example/">', 1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=CHROMIUM,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                page = browser.new_page(viewport={"width": 412, "height": 915})
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.set_default_timeout(7000)
                page.set_content(html, wait_until="domcontentloaded", timeout=30000)
                page.locator('#tabPhone').click()
                page.locator('#phone').fill('2025550100')
                page.locator('#sendCode').click()
                page.wait_for_function("window.__loginRequests.some(x=>x.url.includes('/api/login/start'))")
                first = page.evaluate("window.__loginRequests.find(x=>x.url.includes('/api/login/start'))")
                self.assertEqual(first['body']['phone'], '+12025550100')
                self.assertFalse(page.locator('#resend').is_disabled())
                page.locator('#resend').click()
                page.wait_for_function("window.__loginRequests.some(x=>x.url.includes('/api/login/resend'))")
                self.assertIn('SMS', page.locator('#codeMethod').inner_text())
                self.assertEqual(errors, [], f"Login page runtime errors: {errors}")
            finally:
                browser.close()


    def test_connect_page_turns_failed_fetch_into_actionable_same_origin_error(self):
        html = (ROOT / "app" / "static" / "connect.html").read_text(encoding="utf-8")
        import re
        html = re.sub(r'<link[^>]+>', '', html)
        html = re.sub(r'<script[^>]+src=["\'][^"\']+["\'][^>]*></script>', '', html)
        html = html.replace(
            "const qs=new URLSearchParams(location.search),ticket=qs.get('ticket')||location.hash.slice(1),$=id=>document.getElementById(id);",
            "const qs=new URLSearchParams('ticket=smoke'),ticket='smoke',$=id=>document.getElementById(id);",
        )
        stub = ("<script>window.intlTelInput=(input,opts)=>({getNumber:()=>'+12025550100',getSelectedCountryData:()=>({dialCode:'1'})});"
                "window.fetch=async()=>{throw new TypeError('Failed to fetch')};</script>")
        html = html.replace('<script>\nconst qs=', stub + '<script>\nconst qs=', 1)
        html = html.replace("window.location.origin", "'https://panel.example'")
        html = html.replace('<head>', '<head><base href="https://panel.example/connect">', 1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=CHROMIUM,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                page = browser.new_page(viewport={"width": 412, "height": 915})
                page.set_default_timeout(7000)
                page.set_content(html, wait_until='domcontentloaded', timeout=15000)
                page.locator('#tabPhone').click()
                page.locator('#phone').fill('2025550100')
                page.locator('#sendCode').click()
                self.assertIn('Login serveriga (panel.example) ulanish uzildi', page.locator('#msg').inner_text())
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
