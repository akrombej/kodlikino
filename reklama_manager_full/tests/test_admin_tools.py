import shutil, tempfile, unittest, zipfile
from pathlib import Path
from app import db, admin_tools

class AdminToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = db.DB_PATH
        db.DB_PATH = str(Path(self.tmp.name) / 'rm.sqlite3')
        db.init_db(); admin_tools.init_admin_tools()
        db.register_user(1001, 'one', 'One')
        db.register_user(1002, 'two', 'Two')
        db.execute("UPDATE users SET premium_until=9999999999 WHERE telegram_id=1002")

    def tearDown(self):
        db.DB_PATH = self.old
        self.tmp.cleanup()

    def _patch_export_paths(self, base: Path):
        admin_tools.DATA = base
        admin_tools.MEDIA_DIR = base / 'media'
        admin_tools.TEMPLATE_MEDIA_DIR = base / 'template_media'
        admin_tools.ASSETS = base / 'broadcast_assets'
        admin_tools.BACKUPS = base / 'backups'
        for p in (admin_tools.MEDIA_DIR, admin_tools.TEMPLATE_MEDIA_DIR, admin_tools.ASSETS, admin_tools.BACKUPS):
            p.mkdir(parents=True, exist_ok=True)

    def test_sqlite_snapshot_is_consistent(self):
        snap = admin_tools.make_database_snapshot()
        try:
            import sqlite3
            c = sqlite3.connect(str(snap))
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM users').fetchone()[0], 2)
            c.close()
        finally: snap.unlink(missing_ok=True)

    def test_broadcast_audience_is_snapshotted(self):
        job = admin_tools.create_broadcast(admin_id=1001, audience='premium', content_type='text', body='Salom')
        self.assertEqual(job['total'], 1)
        self.assertEqual(db.one('SELECT telegram_id FROM admin_broadcast_recipients WHERE broadcast_id=?',(job['id'],))['telegram_id'],1002)


    def test_failed_recipients_can_be_retried_but_unknown_are_not_replayed(self):
        job = admin_tools.create_broadcast(admin_id=1001, audience='all', content_type='text', body='x')
        db.execute("UPDATE admin_broadcasts SET status='completed' WHERE id=?",(job['id'],))
        db.execute("UPDATE admin_broadcast_recipients SET status='failed' WHERE broadcast_id=? AND telegram_id=1001",(job['id'],))
        db.execute("UPDATE admin_broadcast_recipients SET status='unknown' WHERE broadcast_id=? AND telegram_id=1002",(job['id'],))
        self.assertEqual(admin_tools.retry_failed_recipients(job['id']),1)
        rows=db.all_rows('SELECT telegram_id,status FROM admin_broadcast_recipients WHERE broadcast_id=? ORDER BY telegram_id',(job['id'],))
        self.assertEqual(rows[0]['status'],'pending')
        self.assertEqual(rows[1]['status'],'unknown')

    def test_empty_text_broadcast_rejected(self):
        with self.assertRaises(ValueError):
            admin_tools.create_broadcast(admin_id=1001,audience='all',content_type='text',body=' ')


    def test_recipient_claim_is_atomic_and_single_use(self):
        job = admin_tools.create_broadcast(admin_id=1001, audience='all', content_type='text', body='x')
        self.assertTrue(admin_tools.claim_broadcast_recipient(job['id'], 1001, 100))
        self.assertFalse(admin_tools.claim_broadcast_recipient(job['id'], 1001, 101))
        row = db.one('SELECT status,attempts FROM admin_broadcast_recipients WHERE broadcast_id=? AND telegram_id=?',(job['id'],1001))
        self.assertEqual(row['status'],'sending')
        self.assertEqual(row['attempts'],1)

    def test_unknown_audience_rejected(self):
        with self.assertRaises(ValueError):
            admin_tools.create_broadcast(admin_id=1001,audience='unknown',content_type='text',body='x')


    def test_memory_export_bundle_contains_database_and_managed_folders(self):
        base = Path(self.tmp.name) / 'data'
        base.mkdir(parents=True, exist_ok=True)
        self._patch_export_paths(base)
        (admin_tools.MEDIA_DIR / 'movie.mp4').write_bytes(b'media-file')
        (admin_tools.TEMPLATE_MEDIA_DIR / 'template.json').write_text('{"x":1}', encoding='utf-8')
        (admin_tools.ASSETS / 'asset.bin').write_bytes(b'asset')
        archive, snapshot, staging = admin_tools.build_memory_export_bundle()
        try:
            with zipfile.ZipFile(archive) as zf:
                names = set(zf.namelist())
            self.assertTrue(any(n.endswith('/database/reklama_manager.sqlite3') for n in names))
            self.assertTrue(any('managed_data/media/movie.mp4' in n for n in names))
            self.assertTrue(any('managed_data/template_media/template.json' in n for n in names))
            self.assertTrue(any('managed_data/broadcast_assets/asset.bin' in n for n in names))
        finally:
            snapshot.unlink(missing_ok=True)
            shutil.rmtree(staging, ignore_errors=True)

if __name__ == '__main__': unittest.main()
