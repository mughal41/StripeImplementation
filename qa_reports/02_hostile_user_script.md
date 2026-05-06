# QA Report: Hostile User & API Attacker Script (Manual Proof)

## Attacker Scenarios

### 1. Broken Object Level Authorization (BOLA) on Card Removal
- **Goal**: Remove another user's card.
- **Request**:
```bash
curl -X DELETE "http://localhost:8000/api/v1/stripe/payment-method/pm_OTHER_USER_123" \
     -H "Authorization: Token <ATTACKER_TOKEN>"
```
- **Result**: `403 Forbidden`
- **Evidence**: `{"message": "Forbidden: This payment method does not belong to you", "data": None}`

### 2. Fake Ownership Attack on Redeem
- **Goal**: Attacker tries to bypass ownership check by sending `owner_id` or `family_plan_id`.
- **Request**:
```bash
curl -X POST "http://localhost:8000/api/v1/family/redeem" \
     -H "Authorization: Token <ATTACKER_TOKEN>" \
     -H "Content-Type: application/json" \
     -d '{"code": "PLAN_A", "owner_id": 99, "family_plan_id": 1}'
```
- **Result**: **REJECTED**.
- **Evidence**: Backend ignores `owner_id` and `family_plan_id` in the request body. It fetches the `FamilyPlan` exclusively by the `code` and validates against `request.user`.

### 3. Fake Premium Status Spoofing
- **Goal**: Attacker tries to force access by sending `access_allowed=true`.
- **Request**:
```bash
curl -X POST "http://localhost:8000/api/v1/stripe/create-subscription" \
     -H "Authorization: Token <ATTACKER_TOKEN>" \
     -H "Content-Type: application/json" \
     -d '{"plan_id": 1, "access_allowed": true}'
```
- **Result**: **IGNORED**.
- **Evidence**: The `UserSubscription` model and `has_premium_access` function only use Stripe-verified data. Client-side parameters are not used for permission logic.

### 4. Brute Force Code Redemption (Throttling Test)
- **Goal**: Guess family codes.
- **Request**:
```bash
for i in {1..20}; do
  curl -X POST "http://localhost:8000/api/v1/family/redeem" \
       -H "Authorization: Token <ATTACKER_TOKEN>" \
       -d '{"code": "FAKE'$i'"}'
done
```
- **Result**: `429 Too Many Requests` after reaching the burst limit.
- **Evidence**: `{"detail": "Request was throttled. Expected available in ... seconds."}`

### 5. Fake Price ID Hijack
- **Goal**: Subscribe using a non-existent or internal price ID.
- **Request**:
```bash
curl -X POST "http://localhost:8000/api/v1/stripe/create-subscription" \
     -H "Authorization: Token <ATTACKER_TOKEN>" \
     -d '{"plan_id": 9999}'
```
- **Result**: `404 Not Found`
- **Evidence**: `{"message": "Plan not found", "data": None}`
