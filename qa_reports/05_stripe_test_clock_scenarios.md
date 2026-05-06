# QA Report: Stripe Test Clock & Lifecycle Scenarios

These scenarios describe how to verify time-based billing events using Stripe Test Clocks.

## Scenario 1: Trial Ending with Valid Card
- **Goal**: Verify trial automatically transitions to active.
- **Steps**:
  1. Create customer with `TestClock`.
  2. Start subscription with `trial_period_days=7` and a valid card.
  3. Verify DB: `status="trialing"`, `access_allowed=true`.
  4. Advance `TestClock` 8 days.
- **Stripe Event**: `invoice.payment_succeeded`.
- **Backend Result**: `UserSubscription.status` updated to `active`.
- **Evidence**: `StripeEventLog` record for `invoice.payment_succeeded`.

## Scenario 2: Trial Ending Without Card
- **Goal**: Verify access is cut if no card is present.
- **Steps**:
  1. Start trial on `No Card Plan`.
  2. Verify DB: `status="trialing"`, `access_allowed=true`.
  3. Advance `TestClock` 8 days.
- **Stripe Event**: `customer.subscription.deleted` (due to `cancel` end_behavior).
- **Backend Result**: `UserSubscription.status` updated to `canceled`.
- **Evidence**: `GET /api/v1/stripe/subscription-status` returns `premium_access: false`.

## Scenario 3: Monthly Renewal success
- **Goal**: Verify continuous access.
- **Steps**:
  1. Active subscription.
  2. Advance `TestClock` 31 days.
- **Stripe Event**: `invoice.payment_succeeded`.
- **Backend Result**: `current_period_end` updated in DB. Status remains `active`.

## Scenario 4: Renewal Failure & Recovery (Smart Retry)
- **Goal**: Verify grace period and recovery.
- **Steps**:
  1. Active subscription.
  2. Update card to `pm_card_chargeCustomerFail`.
  3. Advance `TestClock` 31 days.
  4. **Stripe Event**: `invoice.payment_failed` (Retry 1).
  5. Backend: Status becomes `past_due`.
  6. Update card to `pm_card_visa` (Valid).
  7. Advance `TestClock` 1 day (Wait for Stripe Smart Retry).
  8. **Stripe Event**: `invoice.payment_succeeded`.
- **Backend Result**: Status restored to `active`. Access restored.

## Scenario 5: Family Owner Renewal Failure
- **Goal**: Verify members lose access if owner fails payment.
- **Steps**:
  1. Owner buys Family Plan. 6 members joined.
  2. Advance `TestClock` 31 days with failing card.
  3. **Stripe Event**: `invoice.payment_failed`.
- **Backend Result**: `FamilyPlan.access_allowed` set to `False`.
- **Member Impact**: `has_premium_access(member_user)` now returns `False`.
- **Evidence**: Member `GET /subscription-status` returns `false`.
