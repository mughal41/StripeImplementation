import uuid
import datetime
from django.utils import timezone
from .models import UserSubscription, FamilyPlan, FamilyMember, FamilyPlanLog

def check_user_premium_access(user):
    if not user.is_authenticated:
        return False

    try:
        sub = user.subscription
        if sub.status in ['active', 'trialing']:
            return True
        if sub.status == 'canceled' and sub.current_period_end and sub.current_period_end > timezone.now():
            return True
    except UserSubscription.DoesNotExist:
        pass

    owned_plans = user.owned_family_plans.filter(
        status__in=['active', 'trialing'],
        access_allowed=True
    )
    if owned_plans.exists():
        return True

    memberships = user.family_memberships.filter(
        status='active',
        family_plan__access_allowed=True,
        family_plan__status__in=['active', 'trialing']
    )
    if memberships.exists():
        return True

    return False

def generate_family_code():
    return uuid.uuid4().hex[:12].upper()

def format_family_code(code):
    return code.replace('-', '').upper()

def create_family_log(family_plan, action, performed_by=None, email=None, details=None):
    if details is None:
        details = {}
    FamilyPlanLog.objects.create(
        family_plan=family_plan,
        action=action,
        performed_by=performed_by,
        email=email,
        details=details
    )

def update_user_subscription_from_stripe(subscription_data, event_type=None):
    sub_id = subscription_data.get('id')
    status = subscription_data.get('status')
    current_period_end = datetime.datetime.fromtimestamp(subscription_data.get('current_period_end'), tz=datetime.timezone.utc)
    
    try:
        user_sub = UserSubscription.objects.get(stripe_subscription_id=sub_id)
        user_sub.status = status
        user_sub.current_period_end = current_period_end
        if event_type == 'customer.subscription.deleted':
            user_sub.cancel_at_period_end = False
        user_sub.save()
    except UserSubscription.DoesNotExist:
        pass

def update_family_plan_from_stripe(subscription_data):
    sub_id = subscription_data.get('id')
    status = subscription_data.get('status')
    current_period_end = datetime.datetime.fromtimestamp(subscription_data.get('current_period_end'), tz=datetime.timezone.utc)
    
    try:
        family_plan = FamilyPlan.objects.get(stripe_subscription_id=sub_id)
        family_plan.status = status
        family_plan.access_allowed = status in ['active', 'trialing']
        family_plan.current_period_end = current_period_end
        family_plan.save()
    except FamilyPlan.DoesNotExist:
        pass

def send_custom_email(user_email, template_name, context=None):
    from django.conf import settings
    if not getattr(settings, 'EMAIL_FEATURE_ENABLED', False):
        print(f"EMAIL DISABLED: Skipping {template_name} to {user_email}")
        return
    
    # Placeholder for Mailgun/SMTP logic
    print(f"SENDING EMAIL: {template_name} to {user_email} with context {context}")
