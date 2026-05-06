# QA Report: Beginner User Journey Script

## Overview
This script simulates a first-time user who knows nothing about the app's internal workings.

---

### Step 1: Sign up & View Plans
- **Action**: Create account and navigate to the "Plans" screen.
- **Parameters**: `GET /api/v1/stripe/config` (Success check)
- **Response**: `200 OK`
- **Outcome**: User can see they are trial eligible.

### Step 2: Attempt Premium Access (Unsubscribed)
- **Action**: Tap on a premium feature without paying.
- **Parameters**: `GET /api/v1/stripe/subscription-status`
- **Response**: `200 OK` -> `{"data": {"premium_access": false}}`
- **Outcome**: Feature is locked. UI redirects to Plan selection.

### Step 3: Setup Payment Method
- **Action**: User decides to subscribe and adds a card via PaymentSheet.
- **Parameters**: `POST /api/v1/stripe/setup-payment-sheet`
- **Response**: `200 OK` -> Returns `setupIntent` and `ephemeralKey`.
- **Outcome**: Stripe SDK handles card entry. Card is securely attached to customer `cus_xxx`.

### Step 4: Start Subscription
- **Action**: User taps "Subscribe" to the Individual Plan.
- **Parameters**: `POST /api/v1/stripe/create-subscription` -> `{"plan_id": 1}`
- **Response**: `200 OK` -> `{"status": "active"}` (if paid) or `{"status": "trialing"}`.
- **Outcome**: User now has premium access.

### Step 5: Verify Access
- **Action**: Re-check status.
- **Parameters**: `GET /api/v1/stripe/subscription-status`
- **Response**: `200 OK` -> `{"data": {"premium_access": true}}`
- **Outcome**: Feature is unlocked. User is happy.

### Step 6: Join Family Plan (Scenario)
- **Action**: Friend gives User a code `FAM-CODE-123`.
- **Parameters**: `POST /api/v1/family/redeem` -> `{"code": "FAM-CODE-123"}`
- **Response**: `200 OK`
- **Outcome**: User joins family and sees "Role: Member" in `/api/v1/family/plan`.
