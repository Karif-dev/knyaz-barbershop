import os
import tempfile
import unittest
from unittest.mock import patch

os.environ['DISABLE_BACKGROUND_SYNC'] = '1'
import app
import sync_check


class SyncCheckTests(unittest.TestCase):
    def test_revision_and_expiration_are_required(self):
        with patch.dict(os.environ, {'RAILWAY_GIT_COMMIT_SHA': 'f'*40}, clear=True), patch('time.time', return_value=5000):
            for token in ('off', 'f'*40 + ':later', 'c'*40 + ':5100', 'f'*40 + ':5000', 'f'*40 + ':7000'):
                os.environ['SYNC_CHECK_ONCE'] = token
                self.assertIsNone(sync_check.requested_check())
            os.environ['SYNC_CHECK_ONCE'] = 'f'*40 + ':5100'
            self.assertEqual(sync_check.requested_check(), '5100')

    def test_once_even_after_failure_and_worker_recycle(self):
        with tempfile.TemporaryDirectory() as tmp, patch('tempfile.gettempdir', return_value=tmp), patch('time.sleep'), patch('sync_check.requested_check', return_value='5100'), patch.object(app, '_fetch_yclients_services', side_effect=TimeoutError) as prices, patch('update_reviews.sync', return_value={'ok':True}) as reviews:
            app._verify_scheduled_sync('1000')
            prices.assert_not_called()
            app._verify_scheduled_sync('5100')
            app._verify_scheduled_sync('5100')
            prices.assert_called_once_with()
            reviews.assert_called_once_with(dry_run=True)

    def test_empty_prices_do_not_replace_existing_prices(self):
        with patch.object(app, '_fetch_yclients_services', return_value=[]), patch.object(app, '_persist_yclients_services') as persist:
            self.assertFalse(app._sync_prices_once())
            persist.assert_not_called()

    def test_sync_uses_normal_persistence_and_reports_pending(self):
        rows = [{'name':'Стрижка','price':1500}]
        with patch.object(app, '_fetch_yclients_services', return_value=rows), patch.object(app, '_persist_yclients_services', return_value=(True, True)) as persist:
            self.assertFalse(app._sync_prices_once())
            self.assertEqual(persist.call_args.args[0], rows)

    def test_nonvisual_resources_are_kept(self):
        from unittest.mock import Mock
        import update_reviews
        for resource in ('document','xhr','fetch','stylesheet','script','other','font','image','media'):
            route = Mock()
            route.request.resource_type = resource
            update_reviews._review_request(route)
            if resource in ('font','image','media'):
                route.abort.assert_called_once_with()
                route.continue_.assert_not_called()
            else:
                route.continue_.assert_called_once_with()
                route.abort.assert_not_called()

    def test_review_dry_run_compares_without_overwrite(self):
        from pathlib import Path
        import update_reviews
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'index.html'
            data = '<span class="rb-count">old</span>'
            path.write_text(data)
            with patch.object(update_reviews, 'HTML_FILE', str(path)), patch.object(update_reviews, 'fetch_playwright',return_value=('', [], '12 отзывов 15 оценок')):
                result = update_reviews.sync(dry_run=True)
                self.assertTrue(result['changed'])
                self.assertEqual(path.read_text(), data)
                self.assertTrue(update_reviews.sync()['changed'])
                self.assertIn('12 отзывов', path.read_text())
