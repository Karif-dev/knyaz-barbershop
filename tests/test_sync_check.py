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
        with tempfile.TemporaryDirectory() as tmp, patch('tempfile.gettempdir', return_value=tmp), patch('time.sleep'), patch('sync_check.requested_check', return_value='5100'), patch.object(app, '_sync_prices_once', side_effect=TimeoutError) as prices, patch.object(app, '_sync_reviews', return_value={'ok':True}) as reviews:
            app._verify_scheduled_sync('1000')
            prices.assert_not_called()
            app._verify_scheduled_sync('5100')
            app._verify_scheduled_sync('5100')
            prices.assert_called_once_with()
            reviews.assert_called_once_with()

    def test_empty_prices_do_not_replace_existing_prices(self):
        with patch.object(app, '_fetch_yclients_services', return_value=[]), patch.object(app, '_persist_yclients_services') as persist:
            self.assertFalse(app._sync_prices_once())
            persist.assert_not_called()

    def test_sync_uses_normal_persistence_and_reports_pending(self):
        rows = [{'name':'Стрижка','price':1500}]
        with patch.object(app, '_fetch_yclients_services', return_value=rows), patch.object(app, '_persist_yclients_services', return_value=(True, True)) as persist:
            self.assertFalse(app._sync_prices_once())
            self.assertEqual(persist.call_args.args[0], rows)
