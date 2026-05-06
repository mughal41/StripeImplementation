from rest_framework import serializers
from .models import SubscriptionPlan, UserSubscription, FamilyPlan, FamilyMember

class SubscriptionPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPlan
        fields = '__all__'

class UserSubscriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserSubscription
        fields = '__all__'

class FamilyPlanSerializer(serializers.ModelSerializer):
    members_count = serializers.SerializerMethodField()
    
    class Meta:
        model = FamilyPlan
        fields = [
            'id', 'code', 'status', 'max_members', 'members_count', 
            'access_allowed', 'trial_start', 'trial_end', 
            'current_period_end', 'is_active'
        ]
        
    def get_members_count(self, obj):
        return obj.members.filter(status='active').count()

class FamilyMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyMember
        fields = ['id', 'email', 'status', 'redeemed_at']

# Input Serializers
class SetupPaymentSheetSerializer(serializers.Serializer):
    # Empty if we just want to set it up for the authenticated user
    pass

class CreateSubscriptionSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(required=True)
    
class UpdateSubscriptionSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(required=True)
    change_type = serializers.ChoiceField(choices=['upgrade', 'downgrade'])
    effective_date = serializers.ChoiceField(choices=['now', 'period_end'], default='now')

class CancelSubscriptionSerializer(serializers.Serializer):
    at_period_end = serializers.BooleanField(default=True)

class AddPaymentMethodSerializer(serializers.Serializer):
    payment_method_id = serializers.CharField(required=True)

class SchedulePlanChangeSerializer(serializers.Serializer):
    price_id = serializers.CharField(required=True)
    effective_date = serializers.ChoiceField(choices=['period_end'], default='period_end')

class RefundSerializer(serializers.Serializer):
    payment_intent_id = serializers.CharField(required=True)
    amount = serializers.IntegerField(required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_null=True)

class RedeemFamilyCodeSerializer(serializers.Serializer):
    code = serializers.CharField(required=True)

class RevokeFamilyMemberSerializer(serializers.Serializer):
    member_id = serializers.IntegerField(required=True)
