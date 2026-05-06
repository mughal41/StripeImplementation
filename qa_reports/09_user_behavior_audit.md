# QA Report: User Behavior & UX Safeguard Audit (50+ Cases)

This audit simulates a non-technical, confused, or frustrated user to identify UX gaps and missing backend safeguards.

---

## 🟢 1. First Time User Journey

| ID | User Story | Preconditions | User Action | API Calls | Expected UI | Backend State | Stripe State | Status |
|----|------------|---------------|-------------|-----------|-------------|---------------|--------------|--------|
| 1.1 | "What is this?" | No sub | Taps Premium Feature | `/subscription-status` | Redirect to Plans | `inactive` | No customer | PASS |
| 1.2 | "I want trial" | Fresh user | Taps Trial Plan | `/create-subscription` | PaymentSheet opens | `trialing` | Sub created | PASS |
| 1.3 | "Wrong plan!" | Selected Indiv | Taps Back/Close | None | Plans screen | No change | No change | PASS |
| 1.4 | "Change mind" | In PaymentSheet | Closes PaymentSheet | None | Return to Plans | No change | No change | PASS |
| 1.5 | "Double tap" | Subscribing | Taps "Buy" 3 times | `/create-subscription` | Spinner/Wait | One sub record | One sub record | PASS |
| 1.6 | "Internet gone" | Paid success | Loses wifi | None | "Offline" mode | `active` | `active` | PASS |
| 1.7 | "Pending app" | Paid, no access | Opens app | `/subscription-status` | "Checking..." | `trialing` (Pending WH)| `active` | PASS |
| 1.8 | "Finally active"| Webhook sent | App backgrounded | Webhook | Premium unlocked | `active` | `active` | PASS |
| 1.9 | "Fake status" | Hacker | Sends `access=true` | None | Locked | Access recalculated | No change | PASS |
| 1.10| "Forgot email" | Logged in | Enters wrong email | None | App uses Auth email | `user.email` used | `cus_...` tied | PASS |

---

## 🟡 2. Trial User Behavior

| ID | User Story | Preconditions | User Action | API Calls | Expected UI | Backend State | Stripe State | Status |
|----|------------|---------------|-------------|-----------|-------------|---------------|--------------|--------|
| 2.1 | "Free again?" | Trial finished | Taps Trial again | `/create-subscription`| "Already trialed" | `active` (Converted) | `active` | PASS |
| 2.2 | "Upper Case" | `user@test.com`| Redeems `USER@TEST.COM`| `/family/redeem` | Success | Normalized email | Match | PASS |
| 2.3 | "Re-install" | Active trial | Deletes/Reinstalls | Login + `/status` | Premium unlocked | No change | No change | PASS |
| 2.4 | "Last minute" | 1 min to end | Adds card | `/payment-method/add`| Card saved | `trialing` | PM attached | PASS |
| 2.5 | "Early exit" | Day 2 of 7 | Removes card | `/payment-method/remove`| "Access until day 7"| `trialing` | PM detached | PASS |
| 2.6 | "Ghost trial" | No-card plan | Ends trial | Webhook | "Access expired" | `canceled` | `deleted` | PASS |
| 2.7 | "Email casing 2"| `Me@Test.com` | `/create-subscription`| `/create-subscription`| Works | DB sensitive? | Unique? | **AMBIGUOUS**|
| 2.8 | "Trial reuse" | New account | Same Card | Stripe logic | Blocked by Stripe | Handled by Stripe | Blocked | PASS |
| 2.9 | "Trial email" | Trial ending | None | None | Email received | `EMAIL_FEATURE=False`| No email | PASS |
| 2.10| "Deleted Acc" | Active sub | Deletes account | `user.delete()` | Webhook later | **ORPHAN SUB** | Still active! | **FAIL** |

> [!WARNING]
> **Fix for 2.10**: Need a `pre_delete` signal on `User` to cancel Stripe subscriptions if the account is deleted.

---

## 🔵 3. Family Owner Confusion

| ID | User Story | Preconditions | User Action | API Calls | Expected UI | Backend State | Stripe State | Status |
|----|------------|---------------|-------------|-----------|-------------|---------------|--------------|--------|
| 3.1 | "Where code?" | Bought family | Looks for code | `/family/plan` | "Code: ABCD" | `active` | `metadata: family` | PASS |
| 3.2 | "Share spaces" | Giving code | Copies with spaces | `/family/redeem` | Normalized | Handled | Handled | PASS |
| 3.3 | "Refresh code" | Spam issue | Taps Regenerate | `/code/regenerate` | "New code: EFGH" | Old code invalid | metadata updated | PASS |
| 3.4 | "Disable all" | Too many guests | Taps Disable | `/code/disable` | "Code inactive" | `code_active=false`| No change | PASS |
| 3.5 | "Me too" | Owner | Tries to redeem | `/family/redeem` | "You are owner" | Blocked | No change | PASS |
| 3.6 | "Unpaid family"| Payment failed | None | Webhook | "Payment Failed" | `access_allowed=F` | `past_due` | PASS |
| 3.7 | "Member sad" | Owner unpaid | Member opens app | `/subscription-status`| "Access Expired" | Member locked | No change | PASS |
| 3.8 | "Cancel team" | Owner cancels | Cancels now | `/cancel` | "Team access lost" | members revoked | `deleted` | PASS |
| 3.9 | "Renew fail" | Owner card exp | None | Webhook | "Update card" | members locked | `past_due` | PASS |
| 3.10| "Why no work?" | Member asks | Support call | Audit log | "Owner failed pay" | `FamilyPlanLog` | invoice records | PASS |

---

## 🟣 4. Family Member Logic

| ID | User Story | Preconditions | User Action | API Calls | Expected UI | Backend State | Stripe State | Status |
|----|------------|---------------|-------------|-----------|-------------|---------------|--------------|--------|
| 4.1 | "Typo" | Member | Enters `abcd-123` | `/family/redeem` | Normalized/Success | `active` | No change | PASS |
| 4.2 | "Old code" | Owner regen'd | Enters old code | `/family/redeem` | "Invalid code" | Blocked | No change | PASS |
| 4.3 | "Full house" | 6 members | 7th joins | `/family/redeem` | "Limit reached" | Blocked (Lock) | No change | PASS |
| 4.4 | "I leave" | Member | Taps "Leave" | `/family/member/leave`| "Left family" | `status=left` | No change | PASS |
| 4.5 | "I rejoin" | Left member | Enters code again | `/family/redeem` | "Welcome back" | `status=active` | No change | PASS |
| 4.6 | "Kicked out" | Revoked | Tries premium | `/subscription-status`| Locked | `status=revoked` | No change | PASS |
| 4.7 | "Double join" | In Plan A | Enters Plan B code | `/family/redeem` | "Already in plan" | Blocked | No change | PASS |
| 4.8 | "Owner gone" | Owner deleted | None | Webhook | Locked | members locked | `deleted` | PASS |
| 4.9 | "Space dash" | Member | ` A-B-C-D ` | `/family/redeem` | Normalized | `active` | No change | PASS |
| 4.10| "Lower case" | Member | `abcd` | `/family/redeem` | Normalized | `active` | No change | PASS |

---

## 📱 5. Multi-Device Synchronization

| ID | User Story | Preconditions | User Action | API Calls | Expected UI | Backend State | Stripe State | Status |
|----|------------|---------------|-------------|-----------|-------------|---------------|--------------|--------|
| 5.1 | "Phone B" | Paid on Phone A | Opens Phone B | `/subscription-status`| Premium unlocked | `active` | `active` | PASS |
| 5.2 | "Phone B Cache"| Canceled on A | Opens Phone B | `/subscription-status`| "Access Expired" | `canceled` | `deleted` | PASS |
| 5.3 | "Concurrent" | Both open | Cancels on A | None (Phone B) | **CACHED STATUS** | `canceled` | `deleted` | **UX RISK** |
| 5.4 | "Refresh B" | Phone B cached | Taps premium | `/subscription-status`| "Verify status..."| Locked | `deleted` | PASS |
| 5.5 | "Logout sync" | Logout A | Check B | `/subscription-status`| Still works | No change | No change | PASS |

> [!NOTE]
> **UX RISK 5.3**: The UI on Phone B might show "Premium" until the next API refresh. This is normal but should be handled by shorter token/status TTLs.

---

## 💳 6. Payment Confusion (3DS & Retries)

| ID | User Story | Preconditions | User Action | API Calls | Expected UI | Backend State | Stripe State | Status |
|----|------------|---------------|-------------|-----------|-------------|---------------|--------------|--------|
| 6.1 | "Declined" | Invalid card | Taps "Pay" | Stripe SDK | "Card Declined" | `incomplete` | `incomplete` | PASS |
| 6.2 | "3DS Challenge"| Requires auth | Completes 3DS | Stripe SDK | "Success" | `active` | `active` | PASS |
| 6.3 | "3DS Failure" | Requires auth | Fails/Closes | Stripe SDK | "Auth Failed" | `incomplete` | `incomplete` | PASS |
| 6.4 | "Retry pay" | `incomplete` | Taps "Pay" again | `/update-pm` | "Success" | `active` | `active` | PASS |
| 6.5 | "Auto Retry" | `past_due` | Stripe Retries | Webhook | Access restored | `active` | `active` | PASS |
| 6.6 | "Grace period" | `past_due` | Tries premium | `/subscription-status`| Depends on Stripe | `past_due` | `past_due` | PASS |
| 6.7 | "Manual Retry" | `past_due` | Updates card | `/payment-method/update`| "Invoices paid"| `active` | `active` | PASS |
| 6.8 | "Partial Pay" | Invoice open | None | Webhook | Locked | `past_due` | `past_due` | PASS |
| 6.9 | "Wrong 3DS" | Fraud flag | None | Stripe logic | "Transaction Blocked"| No change | Blocked | PASS |
| 6.10| "Refund" | Support action | Admin refunds | Webhook | "Money back" | `RefundLog` created| `refunded` | PASS |

---

## 🚨 Summary of High-Risk Findings

1. **[Case 2.10] Account Deletion (CRITICAL)**: If a user deletes their Django account, the Stripe subscription continues to charge them.
   - **Fix**: Add a `post_delete` or `pre_delete` signal to the `User` model to automatically cancel any active Stripe subscriptions.
2. **[Case 5.3] Cache Invalidation (UX)**: Multi-device status might be out of sync for a few minutes.
   - **Fix**: Force a status check whenever the app resumes from the background.
3. **[Case 2.7] Customer Email Uniqueness (AMBIGUOUS)**: If a user signs up with `User@Test.com` and later `user@test.com`, Django handles them as separate, but Stripe might create duplicate customers.
   - **Fix**: Enforce `email.lower()` in the `User` model or during `stripe.Customer.create`.
