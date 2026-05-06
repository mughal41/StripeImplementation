from django.urls import path
from .views import *

urlpatterns = [
    path("stripe/config", StripeConfigAPIView.as_view(), name="stripe_config"),
    path("stripe/setup-payment-sheet", SetupPaymentSheetAPIView.as_view(), name="setup_payment_sheet"),
    path("stripe/create-subscription", CreateSubscriptionAPIView.as_view(), name="create_subscription"),
    path("stripe/update-subscription", UpdateSubscriptionAPIView.as_view(), name="update_subscription"),
    path("stripe/cancel-subscription", CancelSubscriptionAPIView.as_view(), name="cancel_subscription"),
    path("stripe/subscription-status", SubscriptionStatusAPIView.as_view(), name="subscription_status"),

    path("stripe/payment-method/add", AddPaymentMethodAPIView.as_view(), name="add_payment_method"),
    path("stripe/payment-method/update", UpdatePaymentMethodAPIView.as_view(), name="update_payment_method"),
    path("stripe/payment-method/<str:payment_method_id>", RemovePaymentMethodAPIView.as_view(), name="remove_payment_method"),

    path("stripe/family/subscription/create", CreateFamilySubscriptionAPIView.as_view(), name="create_family_subscription"),
    path("family/plan", FamilyPlanDetailAPIView.as_view(), name="family_plan_detail"),
    path("family/redeem", RedeemFamilyCodeAPIView.as_view(), name="redeem_family_code"),
    path("family/members", FamilyMembersAPIView.as_view(), name="family_members"),
    path("family/member/revoke", RevokeFamilyMemberAPIView.as_view(), name="revoke_family_member"),
    path("family/member/leave", LeaveFamilyPlanAPIView.as_view(), name="leave_family_plan"),
    path("family/code/regenerate", RegenerateFamilyCodeAPIView.as_view(), name="regenerate_family_code"),
    path("family/code/disable", DisableFamilyCodeAPIView.as_view(), name="disable_family_code"),

    path("stripe/webhook", stripe_webhook, name="stripe_webhook"),
]
