# Stripe Subscription & Family Plan Backend (Django)

This project implements a robust, production-grade Stripe subscription system with support for individual trials, family plans, and advanced billing lifecycles. It is built using Django, Django REST Framework (DRF), and the Stripe API.

## 🚀 Quick Start

### 1. Environment Setup
Create a `.env` file or set the following environment variables:
```bash
STRIPE_SECRET_KEY=
STRIPE_WEBHOOK_SECRET=
FAMILY_MEMBER_LIMIT=6
EMAIL_FEATURE_ENABLED=False
```

**Status**: 🟢 Ready for Beta

### 2. Install Dependencies
```bash
pip install django djangorestframework stripe django-cors-headers
```

### 3. Run Migrations & Start Server
```bash
python manage.py makemigrations api
python manage.py migrate
python manage.py runserver
```

---

## 🛠 API Documentation

### Base URL: `/api/v1/`
All endpoints (except Webhook) require `Authorization: Token <your_token>`.

#### 1. Core Stripe Endpoints
| Endpoint | Method | Description | Payload | Security Note |
|----------|--------|-------------|---------|---------------|
| `stripe/setup-payment-sheet` | POST | Initialize Stripe Payment Sheet | None | **Throttled**: 10/min. |
| `stripe/create-subscription` | POST | Start a new trial or paid sub | `{"plan_id": 1}` | **Auto-converts** trials. **Throttled**: 5/min. |
| `stripe/update-subscription` | POST | Change plan mid-cycle | `{"plan_id": 2}` | Handles proration. |
| `stripe/cancel-subscription` | POST | Cancel subscription | `{"at_period_end": true}` | `false` cancels immediately. |
| `stripe/subscription-status` | GET | Check premium access | None | Real-time backend verification. |

#### 2. Payment Method Management
| Endpoint | Method | Description | Payload | Security Note |
|----------|--------|-------------|---------|---------------|
| `stripe/payment-method/add` | POST | Attach a card | `{"payment_method_id": "pm_..."}` | Attaches to auth user. |
| `stripe/payment-method/update` | POST | Update default card | `{"payment_method_id": "pm_..."}` | **Throttled**: 5/min. |
| `stripe/payment-method/<id>` | DELETE | Detach a card | URL Param | **BOLA Protected**: Ownership verified. |

#### 3. Family Plan System
| Endpoint | Method | Description | Payload | Security Note |
|----------|--------|-------------|---------|---------------|
| `stripe/family/subscription/create` | POST | Buy a family plan | `{"plan_id": 3}` | Generates secure 12-char code. |
| `family/plan` | GET | View family details | None | Returns role (Owner/Member). |
| `family/redeem` | POST | Join a family | `{"code": "ABC..."}` | **Throttled**: 5/min. Normalize spaces. |
| `family/members` | GET | List members | None | **Owner only.** |
| `family/member/revoke` | POST | Kick a member | `{"member_id": 1}` | **Owner only.** |
| `family/code/regenerate` | POST | Change invite code | None | **Throttled**: 3/hour. |

---

## 🔒 Production Safeguards
- **Idempotency**: Webhooks use `StripeEventLog` (Event ID + Status + Error tracking) to prevent side-effect duplication.
- **BOLA Protection**: Object-level authorization on Payment Method removal.
- **Account Deletion Safety**: A Django `pre_delete` signal automatically cancels any active Stripe subscriptions when a user deletes their account to prevent "orphan charges."
- **Email Normalization**: All Stripe Customer creation and Family Plan redemptions use `email.lower()` to prevent casing-based duplicate accounts.
- **Throttling**: Scoped rate limiting on all high-risk endpoints (Redeem, Subscribe, Payment Updates).
- **Email Feature Flag**: Control live notifications via `EMAIL_FEATURE_ENABLED`.

---

## 🧪 Testing Guide

### 1. Automated Production Tests
Run the specialized suite for BOLA, Throttling, and Idempotency:
```bash
python manage.py test api
```

### 2. Manual Hostile Attacks (curl)
Test the Throttling and BOLA defenses manually:
```bash
# Brute force redeem (429 check)
for i in {1..10}; do curl -X POST "http://localhost:8000/api/v1/family/redeem" -H "Authorization: Token <TOKEN>" -d '{"code": "FAKE"}' ; done
```

### 3. Stripe Webhook Testing
```bash
stripe listen --forward-to localhost:8000/api/v1/stripe/webhook
stripe trigger invoice.payment_succeeded
```

---

## 📁 Audit & QA Reports
Located in `qa_reports/`:
- `03_qa_test_matrix.md`: Full 75-case technical matrix.
- `06_bug_report.md`: Final resolution tracking.
- `08_beta_readiness_audit.md`: Security gate verification.
- `09_user_behavior_audit.md`: 50+ UX and non-technical user scenarios.

For support, check the [Client Summary](file:///home/mughal41/PycharmProjects/DjangoProject/StripeImplementation/qa_reports/07_client_summary.md).
