# QA Report: Stripe CLI Commands

Use these commands to simulate production events and test the webhook handler.

## Setup
```bash
# Start listening and copy the Webhook Secret to your .env
stripe listen --forward-to localhost:8000/api/v1/stripe/webhook
```

## Basic Scenarios

### 1. Successful Subscription Creation
```bash
stripe trigger customer.subscription.created
```

### 2. Successful Payment (Individual)
```bash
stripe trigger invoice.payment_succeeded --override subscription:sub_xxx
```

### 3. Payment Failure (Grace Period)
```bash
stripe trigger invoice.payment_failed --override subscription:sub_xxx
```

### 4. Subscription Cancellation
```bash
stripe trigger customer.subscription.deleted --override subscription:sub_xxx
```

### 5. Refund
```bash
stripe trigger charge.refunded --override payment_intent:pi_xxx
```

## Family Plan Scenarios

### 1. Family Plan Created
Make sure to include metadata so the backend routes it to the Family logic.
```bash
stripe trigger customer.subscription.created --override "subscription:metadata[plan_type]=family"
```

### 2. Family Plan Payment Succeeded
```bash
stripe trigger invoice.payment_succeeded --override "subscription:metadata[plan_type]=family"
```

### 3. Family Plan Payment Failed
```bash
stripe trigger invoice.payment_failed --override "subscription:metadata[plan_type]=family"
```
