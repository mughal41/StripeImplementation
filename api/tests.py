import json
import uuid
import datetime
from django.test import TransactionTestCase
from django.contrib.auth.models import User
from django.utils import timezone
from django.conf import settings
from rest_framework.test import APIClient
from rest_framework import status
from unittest.mock import patch, MagicMock
import stripe
from .models import (
    SubscriptionPlan, UserSubscription, FamilyPlan, 
    FamilyMember, FamilyPlanLog, RefundLog, StripeEventLog
)

class MockStripeObject(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)

class ProductionReadinessTests(TransactionTestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(username='owner', email='owner@test.com', password='password')
        self.user2 = User.objects.create_user(username='user2', email='user2@test.com', password='password')
        
        self.plan_indiv = SubscriptionPlan.objects.create(
            stripe_price_id='price_indiv_123',
            name='Individual Plan',
            trial_period_days=7,
            trial_requires_payment_method=True
        )

    def get_json(self, response):
        return json.loads(response.content)

    # ==================================================
    # FIX 1: BOLA DETACH PM
    # ==================================================
    @patch('stripe.PaymentMethod.retrieve')
    @patch('stripe.PaymentMethod.detach')
    def test_remove_payment_method_bola_prevention(self, mock_pm_detach, mock_pm_retrieve):
        # Setup: Owner has a card
        UserSubscription.objects.create(user=self.owner, stripe_customer_id='cus_owner')
        mock_pm_retrieve.return_value = MagicMock(customer='cus_owner')
        
        # Attack: User 2 tries to detach Owner's card
        self.client.force_authenticate(user=self.user2)
        UserSubscription.objects.create(user=self.user2, stripe_customer_id='cus_user2')
        
        response = self.client.delete('/api/v1/stripe/payment-method/pm_owner_123')
        self.assertEqual(response.status_code, 403)
        self.assertIn("does not belong to you", self.get_json(response)['message'])
        mock_pm_detach.assert_not_called()

        # Success: Owner detaches own card
        self.client.force_authenticate(user=self.owner)
        response = self.client.delete('/api/v1/stripe/payment-method/pm_owner_123')
        self.assertEqual(response.status_code, 200)
        mock_pm_detach.assert_called_once()

    # ==================================================
    # FIX 2: RATE LIMITING
    # ==================================================
    def test_rate_limiting_redeem(self):
        self.client.force_authenticate(user=self.user2)
        # We hit it 5 times (limit is 5/minute)
        for _ in range(5):
            response = self.client.post('/api/v1/family/redeem', {'code': 'FAKE'})
            # We don't care if code is invalid, we check status code for throttle
            if response.status_code == 429:
                break
        
        # 6th attempt should be blocked
        response = self.client.post('/api/v1/family/redeem', {'code': 'FAKE'})
        self.assertEqual(response.status_code, 429)

    # ==================================================
    # FIX 3: WEBHOOK IDEMPOTENCY & LOGGING
    # ==================================================
    @patch('stripe.Webhook.construct_event')
    def test_webhook_idempotency_extended(self, mock_webhook):
        event_id = 'evt_idem_123'
        payload = {'id': event_id, 'type': 'invoice.payment_succeeded', 'data': {'object': {'subscription': 'sub_123'}}}
        mock_webhook.return_value = payload
        
        # First call
        response = self.client.post('/api/v1/stripe/webhook', payload, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        
        log = StripeEventLog.objects.get(event_id=event_id)
        self.assertEqual(log.status, 'processed')
        
        # Second call
        response = self.client.post('/api/v1/stripe/webhook', payload, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.get_json(response)['message'], "Event already processed")

    @patch('stripe.Webhook.construct_event')
    def test_webhook_failure_logging(self, mock_webhook):
        event_id = 'evt_fail_999'
        # This will fail because 'sub_not_found' doesn't exist and the code will raise error if not handled
        # Actually our code has try/except inside the processing block
        payload = {
            'id': event_id, 
            'type': 'customer.subscription.deleted', 
            'data': {'object': {'id': 'sub_missing'}}
        }
        mock_webhook.return_value = payload
        
        # In views.py, if UserSubscription.objects.get fails, it currently catches it and passes.
        # Let's mock a real error by making a function raise Exception.
        with patch('api.views.update_user_subscription_from_stripe') as mock_proc:
            mock_proc.side_effect = Exception("Stripe API down")
            response = self.client.post('/api/v1/stripe/webhook', payload, content_type='application/json')
            self.assertEqual(response.status_code, 200) # Returns 200 to Stripe
            
            log = StripeEventLog.objects.get(event_id=event_id)
            self.assertEqual(log.status, 'failed')
            self.assertEqual(log.error_message, "Stripe API down")

    # ==================================================
    # FIX 4: EMAIL FEATURE FLAG
    # ==================================================
    @patch('api.functions.print')
    def test_email_disabled_by_decision(self, mock_print):
        from .functions import send_custom_email
        with self.settings(EMAIL_FEATURE_ENABLED=False):
            send_custom_email('test@test.com', 'welcome')
            mock_print.assert_any_call("EMAIL DISABLED: Skipping welcome to test@test.com")
