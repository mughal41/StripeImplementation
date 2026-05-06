from django.db import models
from django.contrib.auth.models import User
from django.conf import settings
import uuid

class SubscriptionPlan(models.Model):
    BEHAVIOR_CHOICES = (
        ('cancel', 'Cancel'),
        ('pause', 'Pause'),
        ('create_invoice', 'Create Invoice'),
    )

    stripe_price_id = models.CharField(max_length=255, unique=True)
    name = models.CharField(max_length=255)
    trial_period_days = models.IntegerField(default=0, null=True, blank=True)
    trial_requires_payment_method = models.BooleanField(default=True)
    missing_payment_method_behavior = models.CharField(
        max_length=20, choices=BEHAVIOR_CHOICES, default='cancel'
    )
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.stripe_price_id})"


class UserSubscription(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='subscription')
    stripe_customer_id = models.CharField(max_length=255, blank=True, null=True)
    stripe_subscription_id = models.CharField(max_length=255, blank=True, null=True)
    stripe_price_id = models.CharField(max_length=255, blank=True, null=True)
    
    status = models.CharField(max_length=50, default='inactive')
    trial_start = models.DateTimeField(null=True, blank=True)
    trial_end = models.DateTimeField(null=True, blank=True)
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} - {self.status}"


class PendingPlanChange(models.Model):
    user_subscription = models.ForeignKey(UserSubscription, on_delete=models.CASCADE, related_name='pending_changes')
    pending_price_id = models.CharField(max_length=255)
    effective_at = models.DateTimeField()
    schedule_id = models.CharField(max_length=255, blank=True, null=True)
    
    created_at = models.DateTimeField(auto_now_add=True)


class RefundLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    payment_intent_id = models.CharField(max_length=255)
    amount = models.IntegerField(null=True, blank=True) # in cents
    reason = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class FamilyPlan(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='owned_family_plans')
    stripe_customer_id = models.CharField(max_length=255, blank=True, null=True)
    stripe_subscription_id = models.CharField(max_length=255, blank=True, null=True)
    stripe_price_id = models.CharField(max_length=255, blank=True, null=True)
    
    code = models.CharField(max_length=50, unique=True)
    code_is_active = models.BooleanField(default=True)
    status = models.CharField(max_length=50, default='inactive')
    
    max_members = models.IntegerField(default=settings.FAMILY_MEMBER_LIMIT)
    access_allowed = models.BooleanField(default=False)
    
    cancel_at_period_end = models.BooleanField(default=False)
    trial_start = models.DateTimeField(null=True, blank=True)
    trial_end = models.DateTimeField(null=True, blank=True)
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = uuid.uuid4().hex[:12].upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"FamilyPlan {self.code} - Owner: {self.owner.username}"


class FamilyMember(models.Model):
    STATUS_CHOICES = (
        ('active', 'Active'),
        ('revoked', 'Revoked'),
        ('left', 'Left'),
        ('expired', 'Expired'),
    )
    
    family_plan = models.ForeignKey(FamilyPlan, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='family_memberships')
    email = models.EmailField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    
    redeemed_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='revoked_members')
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['family_plan', 'email'], name='unique_family_member_email')
        ]

    def __str__(self):
        return f"{self.email} in {self.family_plan.code} ({self.status})"


class FamilyPlanLog(models.Model):
    family_plan = models.ForeignKey(FamilyPlan, on_delete=models.CASCADE, related_name='logs')
    action = models.CharField(max_length=100)
    email = models.EmailField(null=True, blank=True)
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

class StripeEventLog(models.Model):
    STATUS_CHOICES = (
        ('processed', 'Processed'),
        ('failed', 'Failed'),
    )
    event_id = models.CharField(max_length=255, unique=True)
    event_type = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='processed')
    error_message = models.TextField(null=True, blank=True)
    processed_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.event_id} - {self.event_type} ({self.status})"

from django.db.models.signals import pre_delete
from django.dispatch import receiver
import stripe

@receiver(pre_delete, sender=User)
def cancel_stripe_subscription_on_delete(sender, instance, **kwargs):
    """
    Safely cancel Stripe subscription when a user account is deleted 
    to prevent 'orphan' charges.
    """
    try:
        user_sub = UserSubscription.objects.get(user=instance)
        if user_sub.stripe_subscription_id:
            try:
                stripe.Subscription.delete(user_sub.stripe_subscription_id)
            except Exception as e:
                print(f"FAILED TO CANCEL SUB ON DELETE: {e}")
    except UserSubscription.DoesNotExist:
        pass

    try:
        family_plan = FamilyPlan.objects.get(owner=instance)
        if family_plan.stripe_subscription_id:
            try:
                stripe.Subscription.delete(family_plan.stripe_subscription_id)
            except Exception as e:
                print(f"FAILED TO CANCEL FAMILY SUB ON DELETE: {e}")
    except FamilyPlan.DoesNotExist:
        pass
